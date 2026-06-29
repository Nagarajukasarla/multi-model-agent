import os
import json
import logging
from typing import List, Optional
from dotenv import load_dotenv
from pydantic import BaseModel, Field
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.prompts import PromptTemplate
from langchain_core.output_parsers import JsonOutputParser

from utils.json_utils import read_json
from utils.file_utils import read_all_files
from utils.code_generation_utils import load_all_locators, save_generated_code
from agents.code_generation_agent import run_code_generation_agent
from prompts.review_agent_prompt import PROMPT

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# Pydantic models for structured output parsing of code review
class RequirementCoverage(BaseModel):
    testCaseId: str = Field(description="The unique identifier for the test case scenario (e.g. TC-01)")
    is_covered: bool = Field(description="Whether the scenario is fully implemented in the test classes")
    missing_details: Optional[str] = Field(None, description="Details of what is missing, if not covered")

class IncorrectFile(BaseModel):
    file_name: str = Field(description="Relative path of the incorrect file (e.g., src/test/java/com/project/tests/LoginTest.java)")
    error_description: str = Field(description="Explanation of what is wrong (e.g. missing imports, compilation error, syntax error, placeholder TODOs)")
    suggested_fix: str = Field(description="Concrete details on how to fix this error")

class ReviewOutput(BaseModel):
    is_approved: bool = Field(description="True if all code is complete, covers all requirements, and is syntactically/logically correct. False if there are missing requirements or incorrect files.")
    coverage_report: List[RequirementCoverage] = Field(description="Coverage assessment for each test case requirement")
    incorrect_files: List[IncorrectFile] = Field(description="List of files that have errors and need correction")
    general_feedback: str = Field(description="Detailed summary feedback from the review process")

# Pydantic models for structured batch correction
class CorrectedFile(BaseModel):
    file_name: str = Field(description="The path/name of the corrected file (matching the path/name from the input)")
    content: str = Field(description="The complete corrected Java source code contents of the file")

class CorrectionBatchOutput(BaseModel):
    corrected_files: List[CorrectedFile] = Field(description="List of all corrected files")

def strip_code_fences(text: str) -> str:
    """
    Helper function to strip markdown code blocks (e.g., ```java ... ```)
    from corrected file content if the LLM wraps it.
    """
    text = text.strip()
    if text.startswith("```"):
        # Find the end of the first line (e.g., ```java\n)
        first_line_end = text.find("\n")
        if first_line_end != -1:
            text = text[first_line_end:].strip()
        if text.endswith("```"):
            text = text[:-3].strip()
    return text

def run_review_agent(
    requirements_path: str = "output/testable-requirements.json",
    locator_dir: str = "output/locators",
    generated_code_dir: str = "output/generated-tests",
    max_iterations: int = 3
) -> None:
    """
    Agent-C: Code Reviewer & Instructor Agent.
    Evaluates generated automation files against test requirements and locator configurations,
    identifies gaps/errors, triggers targeted code additions via Agent-B, and auto-corrects code files in a single batch API call.
    """
    # Load environmental variables
    load_dotenv()
    api_key = os.getenv("GEMINI_API_KEY")
    model_name = os.getenv("MODEL_NAME")
    
    if not api_key:
        logger.error("GEMINI_API_KEY environment variable is not set. Please configure it in your .env file.")
        raise ValueError("Missing GEMINI_API_KEY environment variable. Please configure it in your .env file.")
        
    logger.info("Starting Agent-C (Reviewer & Instructor Agent)")
    
    for iteration in range(1, max_iterations + 1):
        logger.info(f"\n=== Review Loop Iteration {iteration}/{max_iterations} ===")
        
        # 1. Read requirements
        if not os.path.exists(requirements_path):
            logger.error(f"Requirements file not found at: {requirements_path}")
            return
        requirements = read_json(requirements_path)
        
        # 2. Read locators
        locators_map = load_all_locators(locator_dir)
        
        # Filter and compress locators map to reduce token size
        from utils.locator_utils import get_referenced_pages, filter_and_compress_locators
        referenced_pages = get_referenced_pages(requirements)
        locators_map = filter_and_compress_locators(locators_map, referenced_pages)
        
        # 3. Read generated files
        generated_files = read_all_files(generated_code_dir)
        if not generated_files:
            logger.warning("No generated files found to review. Running Agent-B for initial generation...")
            run_code_generation_agent(requirements_path, locator_dir)
            generated_files = read_all_files(generated_code_dir)
            if not generated_files:
                logger.error("Initial code generation returned empty. Aborting Review Agent execution.")
                return
                
        # 4. Initialize LLM
        logger.info(f"Initializing LLM for review with model: {model_name}")
        llm = ChatGoogleGenerativeAI(
            model=model_name,
            google_api_key=api_key,
            temperature=0.1
        )
        
        # 5. Setup JSON Output Parser for review response
        parser = JsonOutputParser(pydantic_object=ReviewOutput)
        
        prompt = PromptTemplate(
            template=PROMPT,
            input_variables=["requirements", "locators", "generated_code"],
            partial_variables={"format_instructions": parser.get_format_instructions()}
        )
        
        # 6. Execute LangChain sequence to perform review
        chain = prompt | llm | parser
        logger.info("Analyzing requirements coverage and code correctness via Gemini...")
        
        try:
            review_response = chain.invoke({
                "requirements": json.dumps(requirements, indent=2),
                "locators": json.dumps(locators_map, indent=2),
                "generated_code": json.dumps(generated_files, indent=2)
            })
        except Exception as e:
            logger.error(f"Review execution failed: {str(e)}", exc_info=True)
            return
            
        is_approved = review_response.get("is_approved", False)
        coverage_report = review_response.get("coverage_report", [])
        incorrect_files = review_response.get("incorrect_files", [])
        general_feedback = review_response.get("general_feedback", "")
        
        logger.info(f"Review completed. Approved: {is_approved}")
        logger.info(f"General Feedback: {general_feedback}")
        
        if is_approved:
            logger.info("Agent-C has APPROVED the generated test automation suite!")
            print("\n" + "="*30 + " AGENT-C CODE REVIEW APPROVED " + "="*30)
            print(" [OK] All functional requirements are implemented.")
            print(" [OK] Code structures, syntax, and Page Object designs are verified.")
            print("="*90 + "\n")
            break
            
        # Process corrections if not approved
        print("\n" + "="*30 + " AGENT-C CODE REVIEW REJECTED " + "="*30)
        print(" Gaps/Errors found. Initiating auto-correction loop...")
        
        # A. Find missing requirements and regenerate code for them
        uncovered_ids = [item.get("testCaseId") for item in coverage_report if not item.get("is_covered")]
        
        if uncovered_ids:
            logger.info(f"Uncovered requirements identified: {uncovered_ids}")
            uncovered_reqs = [req for req in requirements if req.get("testCaseId") in uncovered_ids]
            
            if uncovered_reqs:
                logger.info(f"Instructing Agent-B to generate code for {len(uncovered_reqs)} missing requirements...")
                run_code_generation_agent(
                    requirements_path=requirements_path,
                    locator_dir=locator_dir,
                    requirements=uncovered_reqs
                )
                # Refresh our local record of generated files
                generated_files = read_all_files(generated_code_dir)
                
        # B. Correct incorrect files in a single batch call to save API calls
        if incorrect_files:
            logger.info(f"Correcting {len(incorrect_files)} files with identified errors in batch...")
            
            errors_list = []
            files_payload = {}
            
            for inc_file in incorrect_files:
                file_name = inc_file.get("file_name")
                error_desc = inc_file.get("error_description")
                fix = inc_file.get("suggested_fix")
                
                # Locate file content
                normalized_name = file_name.replace("\\", "/")
                file_content = generated_files.get(normalized_name)
                
                # Fallback path search
                if not file_content:
                    for k, v in generated_files.items():
                        if k.endswith(normalized_name) or normalized_name.endswith(k):
                            normalized_name = k
                            file_content = v
                            break
                            
                if not file_content:
                    logger.warning(f"Could not locate file '{file_name}' to correct. Skipping.")
                    continue
                
                errors_list.append({
                    "file_name": normalized_name,
                    "error_description": error_desc,
                    "suggested_fix": fix
                })
                files_payload[normalized_name] = file_content
                
            if errors_list:
                BATCH_CORRECTION_PROMPT = """
You are a Senior QA Automation Architect. Your task is to correct errors in multiple Java source files in a TestNG Selenium Page Object Model suite.

Here is the list of files that have errors, along with the descriptions of the errors and the suggested fixes:
---
{errors_list}
---

Here is the current code content of all the files with errors (mapped by their file path):
---
{files_content}
---

INSTRUCTIONS:
1. Fix the errors described for each file.
2. Return the complete corrected code contents for every file.
3. Output the results strictly in the JSON format defined by the schema.

{format_instructions}
"""
                batch_parser = JsonOutputParser(pydantic_object=CorrectionBatchOutput)
                
                batch_prompt = PromptTemplate(
                    template=BATCH_CORRECTION_PROMPT,
                    input_variables=["errors_list", "files_content"],
                    partial_variables={"format_instructions": batch_parser.get_format_instructions()}
                )
                
                batch_chain = batch_prompt | llm | batch_parser
                
                try:
                    batch_response = batch_chain.invoke({
                        "errors_list": json.dumps(errors_list, indent=2),
                        "files_content": json.dumps(files_payload, indent=2)
                    })
                    
                    corrected_files = batch_response.get("corrected_files", [])
                    logger.info(f"Received batch correction response with {len(corrected_files)} files.")
                    
                    for corr_file in corrected_files:
                        corr_name = corr_file.get("file_name")
                        corr_content_raw = corr_file.get("content", "")
                        corr_content = strip_code_fences(corr_content_raw)
                        
                        if corr_name and corr_content:
                            save_generated_code(corr_name, corr_content, generated_code_dir)
                            logger.info(f" [OK] Successfully corrected and saved: {corr_name}")
                        else:
                            logger.warning(f" [FAIL] Empty correction content returned for file: {corr_name}")
                except Exception as e:
                    logger.error(f"Batch correction failed: {str(e)}", exc_info=True)
                    
        logger.info(f"Completed auto-corrections for Iteration {iteration}.")
        
        # Add a sleep delay to allow per-minute token quota to refresh
        import time
        logger.info("Throttling for 5 seconds to prevent API rate limits...")
        time.sleep(5)
        
    else:
        logger.warning(f"Agent-C completed maximum iteration count ({max_iterations}) without absolute approval.")
        print("\n" + "="*30 + " AGENT-C REVIEW COMPLETED (WITH WARNINGS) " + "="*30)
        print(f" Maximum review iterations ({max_iterations}) reached.")
        print(" Some files or requirements may still have unresolved issues. Please review output files manually.")
        print("="*104 + "\n")
