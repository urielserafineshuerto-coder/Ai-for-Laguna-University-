import os
import gradio as gr
import google.generativeai as genai
import PyPDF2
from docx import Document
from fpdf import FPDF
import requests
from bs4 import BeautifulSoup
import json

# Pull the secret key securely from Render
api_key = os.environ.get("AQ.Ab8RN6LwGzMb201RvOv62ZPDkSY1r54y017Th_XJbDRVucM3pQ")

# --- Helper Functions for Data Extraction ---
def extract_pdf_text(file_path):
    text = ""
    try:
        reader = PyPDF2.PdfReader(file_path)
        for page in reader.pages:
            text += page.extract_text() + "\n"
    except Exception as e:
        return f"[PDF Error: {str(e)}]"
    return text

def fetch_url_text(url):
    try:
        response = requests.get(url)
        soup = BeautifulSoup(response.content, 'html.parser')
        paragraphs = soup.find_all('p')
        return " ".join([p.get_text() for p in paragraphs])
    except Exception as e:
        return f"[URL Error: {str(e)}]"

# --- File Generation ---
def create_pdf(text, filename):
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("helvetica", size=11)
    sanitized_text = text.encode('latin-1', 'replace').decode('latin-1')
    pdf.multi_cell(0, 8, text=sanitized_text)
    pdf.output(filename)
    return filename

def create_docx(text, filename):
    doc = Document()
    doc.add_heading('Generated Study Material', 0)
    for line in text.split('\n'):
        doc.add_paragraph(line)
    doc.save(filename)
    return filename

# --- Core AI Generation Function ---
def generate_study_material(text_input, pdf_file, url_input, output_type):
    if not api_key:
        return "⚠️ API Key not found. Please set GEMINI_API_KEY in Render Environment Variables.", None, None, gr.update(visible=False), gr.update(visible=False)
    
    genai.configure(api_key=api_key)
    model = genai.GenerativeModel('gemini-1.5-flash')
    
    source_text = text_input
    if pdf_file is not None:
        source_text += "\n" + extract_pdf_text(pdf_file.name)
    if url_input:
        source_text += "\n" + fetch_url_text(url_input)
        
    if not source_text.strip():
        return "⚠️ Please provide some input text, upload a PDF, or enter a URL.", None, None, gr.update(visible=False), gr.update(visible=False)

    # Determine Prompt based on user choice
    if output_type == "Reviewer (Study Notes)":
        prompt = f"Create a comprehensive study reviewer with structured headings, key concepts, and bullet points based on the following material:\n\n{source_text[:15000]}"
    elif output_type == "Multiple Choice Quiz":
        prompt = f"Create a 10-question multiple-choice quiz based on the following material. Include an Answer Key at the very end.\n\n{source_text[:15000]}"
    elif output_type == "Interactive Flashcards":
         prompt = f"Extract 10 key terms and their definitions from the following text. You MUST output this EXACTLY as a JSON array of objects, like this: [{{\"front\": \"term\", \"back\": \"definition\"}}, ...]. Do not include any other text or markdown.\n\n{source_text[:15000]}"

    try:
        response = model.generate_content(prompt)
        generated_text = response.text.strip()
        
        # Handle standard outputs vs flashcards
        if output_type == "Interactive Flashcards":
            if generated_text.startswith("```json"):
                generated_text = generated_text[7:-3]
            if generated_text.startswith("```"):
                generated_text = generated_text[3:-3]
                
            try:
                flashcard_data = json.loads(generated_text)
                return "Flashcards generated successfully!", None, None, gr.update(visible=True, value=flashcard_data), gr.update(visible=False)
            except json.JSONDecodeError:
                return f"Failed to parse flashcards. AI Output was: {generated_text}", None, None, gr.update(visible=False), gr.update(visible=False)

        else:
            pdf_path = create_pdf(generated_text, "study_material.pdf")
            docx_path = create_docx(generated_text, "study_material.docx")
            return generated_text, pdf_path, docx_path, gr.update(visible=False), gr.update(visible=True)
    
    except Exception as e:
        return f"Error generating content: {str(e)}", None, None, gr.update(visible=False), gr.update(visible=False)

# --- Flashcard State Management ---
def update_card(state, index, show_back):
    if not state:
        return "No flashcards available.", ""
    
    current_card = state[index]
    
    if show_back:
        return gr.update(value=current_card["front"]), gr.update(value=current_card["back"])
    else:
        return gr.update(value=current_card["front"]), gr.update(value="?")

def flip(state, index, is_flipped):
    new_flipped_state = not is_flipped
    front_val, back_val = update_card(state, index, new_flipped_state)
    return back_val, new_flipped_state

def next_card(state, index):
    if not state:
        return 0, False, update_card(state, 0, False)[0], update_card(state, 0, False)[1]
    
    new_index = (index + 1) % len(state)
    front_val, back_val = update_card(state, new_index, False)
    return new_index, False, front_val, back_val

# --- User Interface Layout (Gradio) ---
with gr.Blocks(theme=gr.themes.Soft()) as app:
    gr.Markdown("# 🧠 Smart Study Assistant (Gizmo Clone)")
    
    # Hidden states for tracking flashcards
    flashcard_state = gr.State([])
    current_index = gr.State(0)
    is_flipped = gr.State(False)

    with gr.Row():
        with gr.Column():
            gr.Markdown("### 1. Provide Sources")
            text_in = gr.Textbox(label="Paste Raw Text/Notes", lines=4)
            url_in = gr.Textbox(label="Fetch from Website URL")
            file_in = gr.File(label="Upload a PDF Document", file_types=[".pdf"])
            
            output_type = gr.Radio(
                ["Reviewer (Study Notes)", "Multiple Choice Quiz", "Interactive Flashcards"], 
                label="What do you want to generate?", 
                value="Reviewer (Study Notes)"
            )
            submit_btn = gr.Button("Generate Material", variant="primary")
            
        with gr.Column():
            gr.Markdown("### 2. Output")
            
            # Container for standard text/file output
            with gr.Column(visible=True) as standard_output_col:
                text_out = gr.Textbox(label="Generated Result", lines=15) # Fixed Error Here
                with gr.Row():
                    pdf_out = gr.File(label="Download as PDF")
                    docx_out = gr.File(label="Download as DOCX")
                    
            # Container for interactive flashcards
            with gr.Column(visible=False) as flashcard_col:
                gr.Markdown("### 🃏 Flashcards")
                card_front = gr.Textbox(label="Term (Front)", text_align="center")
                card_back = gr.Textbox(label="Definition (Back)", text_align="center", value="?")
                
                with gr.Row():
                    flip_btn = gr.Button("Flip Card")
                    next_btn = gr.Button("Next Card ➡️")

    # --- Event Wiring ---
    submit_btn.click(
        fn=generate_study_material,
        inputs=[text_in, file_in, url_in, output_type], # Secured API Key Handling Here
        outputs=[text_out, pdf_out, docx_out, flashcard_state, standard_output_col]
    ).then( 
        fn=lambda state: update_card(state, 0, False) if state else (None, None),
        inputs=[flashcard_state],
        outputs=[card_front, card_back]
    ).then( 
        fn=lambda: (0, False),
        inputs=[],
        outputs=[current_index, is_flipped]
    ).then( 
        fn=lambda t: (gr.update(visible=t=="Interactive Flashcards"), gr.update(visible=t!="Interactive Flashcards")),
        inputs=[output_type],
        outputs=[flashcard_col, standard_output_col]
    )

    flip_btn.click(
        fn=flip,
        inputs=[flashcard_state, current_index, is_flipped],
        outputs=[card_back, is_flipped]
    )
    
    next_btn.click(
        fn=next_card,
        inputs=[flashcard_state, current_index],
        outputs=[current_index, is_flipped, card_front, card_back]
    )

# --- Render Production Launch Command ---
app.launch(server_name="0.0.0.0", server_port=int(os.environ.get("PORT", 10000)))
