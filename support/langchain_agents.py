from django.conf import settings
from langchain_google_genai import ChatGoogleGenerativeAI



# initialize anthropic client
llm = ChatGoogleGenerativeAI(
    model=settings.GEMINI_MODEL,
    api_key=settings.GEMINI_API_KEY,
)
