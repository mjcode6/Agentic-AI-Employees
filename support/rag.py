import chromadb
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction
import os
from pypdf import PdfReader


# initilize client
client = chromadb.PersistentClient(path="./chroma_db")

embedding_fn = DefaultEmbeddingFunction()




# get or create collection

collection = client.get_or_create_collection(
            name="ordermanager_doc",
            embedding_function=embedding_fn)

def chunk_text(text,chunk_size=500):
    # chunk =[]
    words = text.split()
    chunks = []
    current_chunk = []
    current_size = 0
    
    for word in words:
        current_chunk.append(word)
        current_size = current_size + len(word) + 1
        
        if current_size >= chunk_size:
            chunks.append("".join(current_chunk))
            current_chunk = []
            current_size = 0
            
            
    if current_chunk:
        chunks.append("".join(current_chunk))
        
    return chunks


def load_documents():
    docs_path = "support/documents/"
    
    documents = []
    ids = []
    
    for filename in os.listdir(docs_path):
        if filename.endswith(".pdf"):
            # filepath: support/documents/refund_policy.pdf
            filepath = os.path.join(docs_path, filename)
            reader =  PdfReader(filepath)
            
            
            raw_text = ""
            for page in reader.pages:
                raw_text += page.extract_text()
            
            
            chunks = chunk_text(raw_text, chunk_size=500)
            
            for chunk in chunks:
                for i, chunk in enumerate(chunks):
                    # 0 chunk 1 then chunk 2
                    documents.append(chunk)
                    ids.append(f"{filename}_{i}")
                    
    if documents:
        collection.add(documents=documents, ids=ids)
    print(f"loaded{len(documents)} chunks into chroma db.")
                
                
                
def search_knowledge_base(query):
    results = collection.query(query_texts=[query], n_results=3)
    
    if not results["documents"][0]:
        return "no relevent info found in company document"
    
    matched_chunks = results["documents"][0]
    return "\n\n".join(matched_chunks)


    
    
        
    