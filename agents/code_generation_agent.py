import os
import json
import logging
from typing import List
from dotenv import load_dotenv
from pydantic import BaseModel, Field
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.prompts import PromptTemplate
from langchain_core.output_parsers import JsonOutputParser

from utils.json_utils import read_json
from utils.code_generation_utils import load_all_locators, save_generated_code, print_generated_files
from prompts.code_generation_prompt import PROMPT

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# Pydantic models for structured output parsing of generated code
class GeneratedFile(BaseModel):
    file_name: str = Field(description="Relative path of the file to generate (e.g. src/test/java/com/project/tests/LoginTest.java, pom.xml, BaseTest.java, LoginPage.java)")
    content: str = Field(description="The complete, production-ready source code contents of the file")

class GeneratedCodeOutput(BaseModel):
    files: List[GeneratedFile] = Field(description="List of all generated files in the Selenium TestNG framework")

def run_code_generation_agent(requirements_path: str = "output/testable-requirements.json", locator_dir: str = "output/locators", requirements: List[dict] = None) -> None:
    """
    Agent-B: Java Selenium Code Generation Agent.
    Generates a complete consolidated TestNG POM framework in a single API call to minimize requests.
    """
    # Load environmental variables
    load_dotenv()
    
    api_key = os.getenv("GEMINI_API_KEY")
    model_name = os.getenv("MODEL_NAME")
    
    if not api_key:
        logger.error("GEMINI_API_KEY environment variable is not set. Please configure it in your .env file.")
        raise ValueError("Missing GEMINI_API_KEY environment variable. Please configure it in your .env file.")
        
    logger.info("Starting Agent-B (Code Generation Agent)")
    
    # 1. Read testable requirements JSON
    if requirements is None:
        if not os.path.exists(requirements_path):
            logger.error(f"Testable requirements file not found at: {requirements_path}")
            raise FileNotFoundError(f"Testable requirements file not found at: {requirements_path}")
            
        logger.info(f"Loading requirements from {requirements_path}")
        requirements = read_json(requirements_path)
    else:
        logger.info(f"Using provided in-memory requirements ({len(requirements)} items)")
    
    # 2. Read locator JSON files
    logger.info(f"Loading locator files from {locator_dir}")
    locators_map = load_all_locators(locator_dir)
    
    # Filter and compress locators map to reduce token size
    from utils.locator_utils import get_referenced_pages, filter_and_compress_locators
    referenced_pages = get_referenced_pages(requirements)
    locators_map = filter_and_compress_locators(locators_map, referenced_pages)
    
    # 3. Initialize LangChain LLM
    logger.info(f"Initializing LLM with model: {model_name}")
    llm = ChatGoogleGenerativeAI(
        model=model_name,
        google_api_key=api_key,
        temperature=0.1
    )
    
    # 4. Setup JSON Output Parser
    parser = JsonOutputParser(pydantic_object=GeneratedCodeOutput)
    
    # Escape any stray braces in prompt template to prevent LangChain PromptTemplate parsing errors
    prompt_template = (
        PROMPT.replace("{requirements}", "__REQUIREMENTS__")
        .replace("{locators}", "__LOCATORS__")
        .replace("{format_instructions}", "__FORMAT_INSTRUCTIONS__")
        .replace("{", "{{")
        .replace("}", "}}")
        .replace("__REQUIREMENTS__", "{requirements}")
        .replace("__LOCATORS__", "{locators}")
        .replace("__FORMAT_INSTRUCTIONS__", "{format_instructions}")
    )

    prompt = PromptTemplate(
        template=prompt_template,
        input_variables=["requirements", "locators"],
        partial_variables={"format_instructions": parser.get_format_instructions()}
    )
    
    logger.info("Generating Java Selenium TestNG framework files via Gemini in a single batch...")
    
    try:
        chain = prompt | llm | parser
        response = chain.invoke({
            "requirements": json.dumps(requirements, indent=2),
            "locators": json.dumps(locators_map, indent=2)
        })
        
        # 5. Parse output and save files
        generated_files = response.get("files", [])
        
        if not generated_files:
            logger.warning("No files were returned in the code generation response.")
            return
            
        logger.info(f"Successfully generated {len(generated_files)} files. Saving to output/generated-tests/...")
        
        saved_file_infos = []
        for file_info in generated_files:
            file_name = file_info.get("file_name")
            content = file_info.get("content")
            
            if file_name and content:
                save_generated_code(file_name, content, "output/generated-tests")
                saved_file_infos.append({"file_name": file_name})
                
        # 6. Print completion metrics to console
        print_generated_files(saved_file_infos)
        logger.info("Agent-B execution completed successfully.")
        
    except Exception as e:
        logger.error(f"Java code generation failed: {str(e)}", exc_info=True)
        print(f"\nCode Generation Error: {str(e)}")
        return
