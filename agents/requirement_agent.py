import os
import json
import logging
from typing import List
from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.prompts import PromptTemplate
from langchain_core.output_parsers import JsonOutputParser
from pydantic import BaseModel, Field


from utils.json_utils import save_json
from tools.crawler import extract_locators
from prompts.requirement_agent_prompt import PROMPT


# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# Define Pydantic models for structured output parsing
class TestCaseRequirement(BaseModel):
    testCaseId: str = Field(description="Unique identifier for the test case scenario, e.g., TC-01, TC-02")
    title: str = Field(description="A clear, descriptive title of what this test case verifies")
    url: str = Field(description="The fully-qualified target URL of the page being tested (e.g. https://shop.example.com/register)")
    preconditions: List[str] = Field(description="List of prerequisites or preconditions required before running the steps")
    steps: List[str] = Field(description="A sequential list of user steps/actions to execute on the page")
    expectedResult: str = Field(description="The expected system behavior or result of the steps")

class RequirementsList(BaseModel):
    requirements: List[TestCaseRequirement] = Field(description="List of all extracted functional test cases")

def run_requirement_agent(srs_text: str) -> None:
    """
    Agent-A: Requirements Extracting & Test Scenarios Generation.
    Analyzes functional requirements text, extracts testable requirements into structured JSON format,
    prints to console, saves to 'output/testable-requirements.json', and triggers the crawler tool on target URLs.
    """
    # Load environment variables
    load_dotenv()
    
    api_key = os.getenv("GEMINI_API_KEY")
    model_name = os.getenv("MODEL_NAME")
    
    if not api_key:
        logger.error("GEMINI_API_KEY environment variable is not set. Please add it to your .env file.")
        raise ValueError("Missing GEMINI_API_KEY environment variable. Please configure it in your .env file.")
        
    logger.info(f"Initializing LLM with model: {model_name}")
    llm = ChatGoogleGenerativeAI(
        model=model_name,
        google_api_key=api_key,
        temperature=0.1
    )
    
    # Setup JSON Output Parser
    parser = JsonOutputParser(pydantic_object=RequirementsList)
    
    prompt_template = PROMPT


    
    prompt = PromptTemplate(
        template=prompt_template,
        input_variables=["srs_text"],
        partial_variables={"format_instructions": parser.get_format_instructions()}
    )
    
    logger.info("Analyzing requirements and generating scenarios via Gemini...")
    
    # Run the chain
    chain = prompt | llm | parser
    response = chain.invoke({"srs_text": srs_text})
    
    # Extract the requirements list from the Pydantic wrapper/raw array
    if isinstance(response, list):
        requirements = response
    elif isinstance(response, dict):
        requirements = response.get("requirements", [])
    else:
        requirements = []
    
    # Print the generated JSON file to the console
    print("\n" + "="*30 + " AGENT-A GENERATED TESTABLE REQUIREMENTS " + "="*30)
    print(json.dumps(requirements, indent=4))
    print("="*100 + "\n")
    
    # Save the output to testable-requirements.json
    output_filepath = os.path.join("output", "testable-requirements.json")
    save_json(requirements, output_filepath)
    logger.info(f"Testable requirements saved to: {output_filepath}")
    
    # Extract unique URLs
    urls = []
    for req in requirements:
        url = req.get("url")
        if url and url not in urls:
            urls.append(url)
            
    logger.info(f"Detected {len(urls)} target URLs to crawl: {urls}")
    
    # Call the crawler tool for each unique URL
    for url in urls:
        logger.info(f"Invoking Crawler tool for URL: {url}")
        extract_locators(url)
        
    logger.info("Agent-A workflow and Crawler tasks completed.")
