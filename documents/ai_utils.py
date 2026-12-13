import os
import json
import pytesseract
from PIL import Image
from llama_index.core import SimpleDirectoryReader, Settings, VectorStoreIndex, Document
from llama_index.embeddings.huggingface import HuggingFaceEmbedding
from django.conf import settings
from groq import Groq as GroqClient
from documents.models import FormSubmission
from .strategies import get_form_strategy

Settings.embed_model = HuggingFaceEmbedding(model_name="BAAI/bge-small-en-v1.5")

# ==========================================
# DESIGN PATTERN: SINGLETON (Groq API Client)
# ==========================================
class GroqClientSingleton:
    """
    Ensures only one instance of the Groq API client is created 
    and shared across the entire application lifecycle.
    """
    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(GroqClientSingleton, cls).__new__(cls)
            groq_api_key = os.environ.get("GROQ_API_KEY", " ") # Insert API KEY here
            cls._instance.client = GroqClient(api_key=groq_api_key)
        return cls._instance

    @classmethod
    def get_client(cls):
        return cls().client

# ==========================================

def perform_semantic_search(query_text):
    """
    Scans physical files AND database records, generating an AI answer.
    """
    all_documents = []

    # ==========================================
    # READ DATABASE RECORDS
    # ==========================================
    submissions = FormSubmission.objects.select_related('submitter', 'template').all()
    
    for sub in submissions:
        db_text = f"Submission ID: SUB-{sub.date_submitted.year}-{sub.id:04d}\n"
        db_text += f"Student Name: {sub.submitter.first_name} {sub.submitter.last_name}\n"
        db_text += f"Student Number / ID: {sub.submitter.username}\n"
        db_text += f"Form Type: {sub.template.title}\n"
        db_text += f"Workflow Status: {sub.get_workflow_status_display()}\n"
        
        if sub.ai_extracted_metadata:
            db_text += f"General Details: {sub.ai_extracted_metadata}\n"

        if hasattr(sub, 'data_changeprog'):
            prog = sub.data_changeprog
            db_text += f"Change of Programme details: Student is requesting to change from {prog.previous_programme_name} ({prog.previous_programme_code}) to {prog.new_programme_name} ({prog.new_programme_code}).\n"
            
        if hasattr(sub, 'data_deferment'):
            def_data = sub.data_deferment
            db_text += f"Deferment details: Leave requested from {def_data.start_date} to {def_data.return_date}. Reason provided: {def_data.reason_for_deferment}.\n"

        # Attach strict metadata to the Document node for date filtering
        doc = Document(
            text=db_text,
            metadata={
                "submission_id": sub.id,  
                "submission_date": sub.date_submitted.strftime('%Y-%m-%d'),
                "student_id": sub.submitter.username
            }
        )
        all_documents.append(doc)

    # ==========================================
    # READ PHYSICAL FILES
    # ==========================================
    documents_dir = os.path.join(settings.MEDIA_ROOT, 'submissions', 'attachments')
    
    if os.path.exists(documents_dir):
        has_files = any(os.path.isfile(os.path.join(documents_dir, f)) for f in os.listdir(documents_dir))
        if has_files:
            try:
                reader = SimpleDirectoryReader(documents_dir)
                file_documents = reader.load_data()
                all_documents.extend(file_documents)
            except Exception as e:
                print(f"Warning: Failed to read physical directory: {e}")

    # ==========================================
    # VECTOR INDEX & LLM SYNTHESIS
    # ==========================================
    if not all_documents:
        return "No data (database records or files) available to search."

    try:
        index = VectorStoreIndex.from_documents(all_documents)
        
        retriever = index.as_retriever(similarity_top_k=5) 
        retrieved_nodes = retriever.retrieve(query_text)
        
        if not retrieved_nodes:
            return {
                "answer": "No relevant context found matching your query in the database or files.",
                "submission_ids": []
            }

        # Extract the database IDs from the nodes LlamaIndex found
        matched_ids = [
            node.metadata.get("submission_id") 
            for node in retrieved_nodes 
            if "submission_id" in node.metadata
        ]

        context_text = "\n".join([node.text for node in retrieved_nodes])
        
        groq = GroqClientSingleton.get_client()
        
        completion = groq.chat.completions.create(
            model="openai/gpt-oss-20b", 
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are an AI assistant for a University Electronic Document Management System. "
                        "Answer the query accurately based ONLY on the provided document context. "
                        "Pay close attention to dates, workflow statuses, and student names. "
                        "Format your responses in plain text paragraphs or simple bullet points. NEVER use Markdown tables."
                    )
                },
                {
                    "role": "user",
                    "content": f"Context Documents:\n{context_text}\n\nQuestion: {query_text}"
                }
            ],
            temperature=0.1,
        )
        
        # Return both  text answer and  IDs for the Django template table
        return {
            "answer": completion.choices[0].message.content,
            "submission_ids": list(set(matched_ids)) 
        }

    except Exception as e:
        return {
            "answer": f"An error occurred during semantic processing: {str(e)}",
            "submission_ids": []
        }

def extract_submission_ocr(submission):
    ocr_text = ""
    attachments = submission.attachments.all() 
    
    for attachment in attachments:
        try:
            img = Image.open(attachment.file.path)
            ocr_text += pytesseract.image_to_string(img) + "\n"
        except Exception as e:
            print(f"OCR failed on file {attachment.file.name}: {e}")
            
    return ocr_text.strip()

def auto_classify_submission(submission):
    """
    FACADE PATTERN: Hides complex AI, OCR, and DB operations.
    STRATEGY PATTERN: Dynamically loads form-specific business rules.
    """
    try:
        groq = GroqClientSingleton.get_client()
        template_title = submission.template.title
        submitter_name = submission.submitter.get_full_name()
        submitter_id = submission.submitter.student_profile.student_number
        sub_date = submission.date_submitted.strftime('%Y-%m-%d') if hasattr(submission.date_submitted, 'strftime') else str(submission.date_submitted)        
        
        # Run OCR
        raw_ocr_text = extract_submission_ocr(submission)

        # Invoke Factory to get the correct Strategy
        strategy = get_form_strategy(template_title)
        
        # Pull the complete merged dictionary 
        complete_form_data_dict = strategy.get_full_dictionary(submission)
        
        # Explicit Boolean Translation for the LLM
        digital_inputs = ""
        if complete_form_data_dict:
            for key, value in complete_form_data_dict.items():
                field_name = key.replace('_', ' ').title()
                
                # If it's a boolean, translate it explicitly for the LLM
                if isinstance(value, bool):
                    if value is True:
                        digital_inputs += f"{field_name}: YES (Selected)\n"
                    else:
                        digital_inputs += f"{field_name}: NO\n"
                # For standard strings/integers, just append them if they exist
                elif value is not None and value != "":
                    digital_inputs += f"{field_name}: {value}\n"
        
        # Let Strategy fetch specific grids (1-to-many) and the AI rules
        extra_inputs, form_rules = strategy.get_ai_evaluation_rules(submission, sub_date)
        digital_inputs += extra_inputs
        
        signature_status = "PRESENT (Digitally Signed)" if submission.student_signature else "MISSING"

        # Construct prompt
        context = f"""
        Document Type: {template_title}
        Student: {submitter_name} ({submitter_id})
        Submission Date: {sub_date}
        Digital Signature Status: {signature_status}
        
        BUSINESS RULES:
        {" ".join(form_rules) if form_rules else "No specific date/logic rules applied."}
        To evaluate if a reason or checkbox is provided, look for the 'YES (Selected)' tags in the digital form inputs below.
        
        DIGITAL FORM INPUTS (Typed by Student):
        \"\"\"{digital_inputs if digital_inputs else "No digital database inputs found."}\"\"\"
        
        RAW OCR TEXT EXTRACTED FROM ATTACHMENT(S):
        \"\"\"{raw_ocr_text if raw_ocr_text else "NO OCR TEXT DETECTED."}\"\"\"
        """
                
        # Enforce JSON mode for strict data parsing
        completion = groq.chat.completions.create(
            model="openai/gpt-oss-20b", 
            response_format={"type": "json_object"},
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a strict university document verification AI reading raw OCR text and DIGITAL FORM INPUTS. "
                        "You must respond ONLY with a valid JSON object containing exactly four keys:\n"
                        "1. 'classification': A short 2-3 word tag (e.g., 'Leave Request', 'Medical Extenuating').\n"
                        "2. 'metadata': A specific, highly detailed single-sentence summary extracted from the OCR and DIGITAL FORM INPUTS.\n"
                        "3. 'confidence_score': A percentage string (e.g., '95%') representing the completeness and properness of the form. Deduct points heavily if fields are missing, rules are broken, or anomalies are detected. Output a high score (90-100%) only if the form perfectly adheres to all BUSINESS RULES.\n"
                        "4. 'anomaly': Evaluate the OCR text and DIGITAL FORM INPUTS against the BUSINESS RULES. "
                        "CRITICAL GIBBERISH RULE: You MUST evaluate the semantic validity of all text inputs. If any text field contains obvious keyboard-smash gibberish (e.g., 'vdsge', 'esgs', 'asdfgh'), random characters, or text that makes zero logical sense in an academic context, this is a SEVERE ANOMALY. You MUST deduct at least 60 points from the confidence score and flag the anomaly as: 'Gibberish or invalid text detected in form inputs.' "
                        "If a specific BUSINESS RULE is broken, state the exact violation. If no rules are broken and the text is semantically valid, return an empty string ''."
                    )
                },
                {
                    "role": "user",
                    "content": context
                }
            ],
            temperature=0.1,
        )
        
        # Safely parse the JSON response
        response_text = completion.choices[0].message.content.strip()
        
        # Strip markdown formatting if Llama includes it
        if response_text.startswith("```json"):
            response_text = response_text[7:]
        elif response_text.startswith("```"):
            response_text = response_text[3:]
            
        if response_text.endswith("```"):
            response_text = response_text[:-3]
            
        response_text = response_text.strip()
        
        parsed_data = json.loads(response_text)
        
        submission.ai_classification = parsed_data.get("classification", "Unclassified")
        submission.ai_extracted_metadata = parsed_data.get("metadata", "Metadata extraction failed.")
        submission.ai_confidence_score = parsed_data.get("confidence_score", "0%")
        
        anomaly_note = parsed_data.get("anomaly", "").strip()
        
        if anomaly_note and anomaly_note.lower() not in ["none", "null", "false", ""]:
            submission.has_anomaly = True
            submission.anomaly_audit_notes = anomaly_note
        else:
            submission.has_anomaly = False
            submission.anomaly_audit_notes = ""
            
        submission.save()
        
    except json.JSONDecodeError as e:
        print(f"AI JSON Parsing Failed: {str(e)}\nRaw Response: {response_text}")
    except Exception as e:
        print(f"AI Auto-Classification Failed: {str(e)}")