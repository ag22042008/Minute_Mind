# pyrefly: ignore [missing-import]
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from langchain_groq import ChatGroq
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_core.runnables import RunnableLambda,RunnablePassthrough
from dotenv import load_dotenv
load_dotenv()
import os
import time



def getllm_groq():
    # CHANGED: max_retries=0 and timeout=60 so a 429 retry-after doesn't hang for minutes
    return ChatGroq(
        model="openai/gpt-oss-120b",
        temperature=0.2,
        max_retries=0,
        timeout=60,
    ).with_retry(stop_after_attempt=2, wait_exponential_jitter=True)

def getllm_gemini():
    # CHANGED: max_retries=0 and timeout=60 prevent nested SDK retries / cloud hangs
    return ChatGoogleGenerativeAI(
        model="gemini-3.1-flash-lite",
        temperature=0.2,
        max_retries=0,
        timeout=60,
    ).with_retry(stop_after_attempt=2, wait_exponential_jitter=True)

def get_resilient_llm():
    # Primary: Gemini (higher limits), Fallbacks: then Groq
    return getllm_gemini().with_fallbacks([getllm_groq()])


def split_transcript(transcript:str)->list:
    splitter=RecursiveCharacterTextSplitter(
        chunk_size=15000,
        chunk_overlap=1000,
    )
    return splitter.split_text(transcript)

def summarize(transcript:str)->str:
    llm=get_resilient_llm()
    map_prompt=ChatPromptTemplate.from_messages(
        [
            ("system","Summarize this portion of a meeting transcript concisely and only in english"),
            ("human","{text}"),
        ]
    )
    map_chain=map_prompt|llm|StrOutputParser()# summarize each chunk section of a video
    chunks=split_transcript(transcript) 
    chunk_summaries = []
    for i, chunk in enumerate(chunks):
        result = map_chain.invoke({"text": chunk})
        chunk_summaries.append(result)
        if i < len(chunks) - 1:
            time.sleep(1.5) # Pauses briefly between chunks to let the API cool down
    combined="\n\n".join(chunk_summaries)
    # summaries may overlapp so we will sumaarise whole finally
    combined_prompt=ChatPromptTemplate.from_messages([
        ("system","You are a expert summariser .combine these partial summaries into a complete professional meeting summary in bullet points ."),
        ("human","{text}"),
    ])
    combined_chain = combined_prompt | llm | StrOutputParser()

    # Recursive reduce: keep summarizing chunks until we have one final chunk that fits in the context window
    combined_chunks = RecursiveCharacterTextSplitter(chunk_size=15000, chunk_overlap=2000).split_text(combined)
    
    # CHANGED: keep chunk_size=15000 (4000 caused an infinite loop when summaries stayed >4000 chars)
    # and cap reduce passes at 3 so it can never hang indefinitely.
    reduce_round = 0
    while len(combined_chunks) > 1 and reduce_round < 3:
        reduce_round += 1
        reduced_summaries = []
        for i, chunk in enumerate(combined_chunks):
            res = combined_chain.invoke({"text": chunk})
            reduced_summaries.append(res)
            if i < len(combined_chunks) - 1:
                time.sleep(1.5) # Pauses briefly between chunks
        new_combined = "\n\n".join(reduced_summaries)
        combined_chunks = RecursiveCharacterTextSplitter(chunk_size=15000, chunk_overlap=1000).split_text(new_combined)
        
    return combined_chain.invoke({"text": "\n\n".join(combined_chunks)[:25000]})

def generate_title(transcript:str)->str:
    llm=get_resilient_llm()
    title_prompt=ChatPromptTemplate.from_messages([
        ("system","Based on the meeting transcript, generate a short professional meeting title "
                "(max 8 words). Only return the title, nothing else."),
        ("human","{text}")
    ])
    text=transcript[:2000]
    title_chain=title_prompt|llm|StrOutputParser()
    return title_chain.invoke({"text":transcript[:2000]})
