import os
import json
import logging
from typing import TypedDict, List, Dict, Any, Optional
from dotenv import load_dotenv

from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.prompts import PromptTemplate
from langchain_core.output_parsers import JsonOutputParser

from langgraph.graph import StateGraph, END

from utils.json_utils import read_json
from utils.file_utils import read_all_files
from utils.code_generation_utils import load_all_locators, save_generated_code
from utils.locator_utils import get_referenced_pages, filter_and_compress_locators
from agents.requirement_agent import run_requirement_agent
from agents.code_generation_agent import run_code_generation_agent
from agents.review_agent import ReviewOutput, CorrectionBatchOutput, strip_code_fences
from prompts.review_agent_prompt import PROMPT as REVIEW_PROMPT

logger = logging.getLogger(__name__)

# Define LangGraph State Schema
class AgentState(TypedDict):
    srs_text: str
    requirements: List[dict]
    locators_map: dict
    generated_files: dict
    is_approved: bool
    coverage_report: List[dict]
    incorrect_files: List[dict]
    general_feedback: str
    iteration: int
    max_iterations: int

# ==========================================
# GRAPH NODE FUNCTIONS
# ==========================================

def requirements_node(state: AgentState) -> dict:
    """
    Node A: Requirements Extraction & Crawling.
    Runs functional analysis (Agent-A) and Selenium crawler, populating requirements and locators.
    """
    logger.info("--- LANGGRAPH NODE: REQUIREMENTS & CRAWLING ---")
    run_requirement_agent(state["srs_text"])
    
    requirements = read_json("output/testable-requirements.json")
    locators_map = load_all_locators("output/locators")
    
    return {
        "requirements": requirements,
        "locators_map": locators_map
    }

def generation_node(state: AgentState) -> dict:
    """
    Node B: Code Generation.
    Runs consolidated Java code generation. If called during retry loops, generates missing code only.
    """
    logger.info("--- LANGGRAPH NODE: CODE GENERATION ---")
    
    requirements_to_generate = state.get("requirements")
    iteration = state.get("iteration", 1)
    
    # Increment iteration if we are in a loop retry cycle
    if state.get("coverage_report") is not None:
        iteration += 1
        logger.info(f"Retrying code generation. Incrementing iteration to: {iteration}")
        
        # Filter to only generate code for uncovered test case IDs
        uncovered_ids = [item.get("testCaseId") for item in state.get("coverage_report", []) if not item.get("is_covered")]
        if uncovered_ids:
            logger.info(f"Targeting only uncovered requirements: {uncovered_ids}")
            requirements_to_generate = [req for req in state.get("requirements", []) if req.get("testCaseId") in uncovered_ids]
            
    run_code_generation_agent(
        requirements_path="output/testable-requirements.json",
        locator_dir="output/locators",
        requirements=requirements_to_generate
    )
    
    generated_files = read_all_files("output/generated-tests")
    return {
        "generated_files": generated_files,
        "iteration": iteration
    }

def review_node(state: AgentState) -> dict:
    """
    Node C: Code Review.
    Evaluates requirements coverage, imports, and syntax.
    """
    logger.info("--- LANGGRAPH NODE: CODE REVIEW ---")
    
    load_dotenv()
    api_key = os.getenv("GEMINI_API_KEY")
    model_name = os.getenv("MODEL_NAME")
    
    requirements = state.get("requirements", [])
    locators_map = state.get("locators_map", {})
    generated_files = read_all_files("output/generated-tests")
    
    # Filter and compress locators map to minimize token counts
    referenced_pages = get_referenced_pages(requirements)
    compressed_locators = filter_and_compress_locators(locators_map, referenced_pages)
    
    llm = ChatGoogleGenerativeAI(
        model=model_name,
        google_api_key=api_key,
        temperature=0.1
    )
    
    parser = JsonOutputParser(pydantic_object=ReviewOutput)
    
    prompt = PromptTemplate(
        template=REVIEW_PROMPT,
        input_variables=["requirements", "locators", "generated_code"],
        partial_variables={"format_instructions": parser.get_format_instructions()}
    )
    
    chain = prompt | llm | parser
    logger.info("Analyzing requirements coverage and code correctness via Gemini...")
    
    try:
        review_response = chain.invoke({
            "requirements": json.dumps(requirements, indent=2),
            "locators": json.dumps(compressed_locators, indent=2),
            "generated_code": json.dumps(generated_files, indent=2)
        })
    except Exception as e:
        logger.error(f"Review execution failed: {str(e)}", exc_info=True)
        return {
            "is_approved": False,
            "coverage_report": [],
            "incorrect_files": [],
            "general_feedback": f"Review execution crashed: {str(e)}"
        }
        
    is_approved = review_response.get("is_approved", False)
    coverage_report = review_response.get("coverage_report", [])
    incorrect_files = review_response.get("incorrect_files", [])
    general_feedback = review_response.get("general_feedback", "")
    
    logger.info(f"Review completed. Approved: {is_approved}")
    logger.info(f"General Feedback: {general_feedback}")
    
    return {
        "is_approved": is_approved,
        "coverage_report": coverage_report,
        "incorrect_files": incorrect_files,
        "general_feedback": general_feedback,
        "generated_files": generated_files
    }

def correction_node(state: AgentState) -> dict:
    """
    Node D: Code Auto-Correction.
    Corrects incorrect files in a single batch call.
    """
    logger.info("--- LANGGRAPH NODE: CODE AUTO-CORRECTION ---")
    
    incorrect_files = state.get("incorrect_files", [])
    generated_files = state.get("generated_files", {})
    iteration = state.get("iteration", 1)
    
    # Increment iteration since we are in a retry/correction cycle
    iteration += 1
    logger.info(f"Initiating batch correction. Incrementing iteration to: {iteration}")
    
    if not incorrect_files:
        logger.info("No incorrect files reported. Skipping correction.")
        return {"iteration": iteration}
        
    load_dotenv()
    api_key = os.getenv("GEMINI_API_KEY")
    model_name = os.getenv("MODEL_NAME")
    
    llm = ChatGoogleGenerativeAI(
        model=model_name,
        google_api_key=api_key,
        temperature=0.1
    )
    
    errors_list = []
    files_payload = {}
    
    for inc_file in incorrect_files:
        file_name = inc_file.get("file_name")
        error_desc = inc_file.get("error_description")
        fix = inc_file.get("suggested_fix")
        
        normalized_name = file_name.replace("\\", "/")
        file_content = generated_files.get(normalized_name)
        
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
                    save_generated_code(corr_name, corr_content, "output/generated-tests")
                    logger.info(f" [OK] Successfully corrected and saved: {corr_name}")
                    generated_files[corr_name] = corr_content
        except Exception as e:
            logger.error(f"Batch correction failed: {str(e)}", exc_info=True)
            
    return {
        "generated_files": generated_files,
        "iteration": iteration
    }

# ==========================================
# CONDITIONAL ROUTING EDGE
# ==========================================

def should_continue(state: AgentState) -> str:
    """
    Evaluates state to route loop transitions.
    """
    is_approved = state.get("is_approved", False)
    iteration = state.get("iteration", 1)
    max_iterations = state.get("max_iterations", 3)
    
    if is_approved:
        logger.info("LangGraph Routing: Approved! Completing pipeline.")
        print("\n" + "="*30 + " AGENT-C CODE REVIEW APPROVED " + "="*30)
        print(" [OK] All functional requirements are implemented.")
        print(" [OK] Code structures, syntax, and Page Object designs are verified.")
        print("="*90 + "\n")
        return "approved"
        
    if iteration >= max_iterations:
        logger.warning(f"LangGraph Routing: Reached maximum iterations ({max_iterations}). Completing pipeline.")
        print("\n" + "="*30 + " AGENT-C REVIEW COMPLETED (WITH WARNINGS) " + "="*30)
        print(f" Maximum review iterations ({max_iterations}) reached.")
        print(" Some files or requirements may still have unresolved issues. Please review output files manually.")
        print("="*104 + "\n")
        return "max_iterations"
        
    coverage_report = state.get("coverage_report", [])
    uncovered_ids = [item.get("testCaseId") for item in coverage_report if not item.get("is_covered")]
    incorrect_files = state.get("incorrect_files", [])
    
    # Throttle delay to refresh per-minute token quota limits
    import time
    logger.info("LangGraph: Throttling for 5 seconds to prevent per-minute rate limit exhaustion...")
    time.sleep(5)
    
    if uncovered_ids:
        logger.info("LangGraph Routing: Missing requirements found. Routing to regeneration.")
        return "regenerate"
    elif incorrect_files:
        logger.info("LangGraph Routing: Code errors found. Routing to correction.")
        return "correct"
    else:
        logger.info("LangGraph Routing: Not approved but no action item identified. Completing.")
        return "approved"

# ==========================================
# COMPILE WORKFLOW GRAPH
# ==========================================

workflow = StateGraph(AgentState)

# Add Nodes
workflow.add_node("requirements", requirements_node)
workflow.add_node("generation", generation_node)
workflow.add_node("review", review_node)
workflow.add_node("correction", correction_node)

# Add Entry & Direct Edges
workflow.set_entry_point("requirements")
workflow.add_edge("requirements", "generation")
workflow.add_edge("generation", "review")
workflow.add_edge("correction", "review")

# Add Conditional Edges
workflow.add_conditional_edges(
    "review",
    should_continue,
    {
        "approved": END,
        "max_iterations": END,
        "regenerate": "generation",
        "correct": "correction"
    }
)

graph = workflow.compile()
