import os
import glob
import logging
from dotenv import load_dotenv

from utils.pdf_utils import extract_pdf_text
from graph.workflow import graph


# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

def main():
    # Load env variables from .env
    load_dotenv()
    
    # Check if input directory exists
    input_dir = "input"
    if not os.path.exists(input_dir):
        logger.error(f"Input directory '{input_dir}' does not exist.")
        print(f"\nError: The '{input_dir}' directory is missing. Please run setup first or create it.")
        return

    # Find PDF files in the input directory
    pdf_files = glob.glob(os.path.join(input_dir, "*.pdf"))
    
    if not pdf_files:
        logger.warning(f"No functional requirements PDF files found in '{input_dir}' directory.")
        print("\n" + "="*80)
        print(" ACTION REQUIRED:")
        print(f" Please place your SRS document (e.g., functional_requirements.pdf) in the '{input_dir}/' directory.")
        print(" Once the file is placed, run this script again to execute the workflow.")
        print("="*80 + "\n")
        return
        
    # Use the first PDF file found
    pdf_path = pdf_files[0]
    logger.info(f"Found requirements PDF: {pdf_path}")
    
    try:
        # Extract text from the PDF
        logger.info(f"Extracting text from PDF: {pdf_path}")
        srs_text = extract_pdf_text(pdf_path)
        
        if not srs_text.strip():
            logger.error("Extracted text content from the PDF is empty.")
            print("\nError: The PDF file appears to have no extractable text content.")
            return
            
        logger.info(f"Successfully extracted {len(srs_text)} characters of text from PDF.")
        
        # Trigger Multi-Agent Pipeline via LangGraph
        initial_state = {
            "srs_text": srs_text,
            "max_iterations": 3,
            "iteration": 1
        }
        graph.invoke(initial_state)
        
    except Exception as e:
        logger.error(f"An error occurred during workflow execution: {str(e)}", exc_info=True)
        print(f"\nWorkflow Execution Failed: {str(e)}")

if __name__ == "__main__":
    main()
