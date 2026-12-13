import os
import pytesseract
from pdf2image import convert_from_path
from PIL import Image

def extract_text_from_file(file_path):
    """
    Extracts raw text from a given image or PDF file using Tesseract OCR.
    """
    text_content = ""
    _, file_extension = os.path.splitext(file_path)
    file_extension = file_extension.lower()

    try:
        if file_extension == '.pdf':
            # Convert PDF pages to a list of images using Poppler
            pages = convert_from_path(file_path)
            for page in pages:
                text_content += pytesseract.image_to_string(page) + "\n"
                
        elif file_extension in ['.png', '.jpg', '.jpeg']:
            # Open and extract text from standard images
            img = Image.open(file_path)
            text_content = pytesseract.image_to_string(img)
            
        else:
            raise ValueError(f"Unsupported file format for OCR: {file_extension}")
            
    except Exception as e:
        print(f"OCR Extraction Error: {e}")
        return None

    return text_content.strip()