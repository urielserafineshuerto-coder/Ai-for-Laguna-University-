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
api_key = os.environ.get("GEMINI_API_KEY")

# --- Helper Functions for Data Extraction ---
def extract_pdf_text(file_path):
    text = ""
    try:
        reader = PyPDF2.PdfReader(file_path)
        for page in reader.pages:
            text += page.extract_text() + "\n"
    except Exception as e:
        return f"[Error sa PDF: {str(e)}]"
    return text

def fetch_url_text(url):
    try:
        response = requests.get(url)
        soup = BeautifulSoup(response.content, 'html.parser')
        paragraphs = soup.find_all('p')
        return " ".join([p.get_text() for p in paragraphs])
    except Exception as e:
        return f"[Error sa URL: {str(e)}]"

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

# --- Core AI Generation Function (Now instructed to use Tagalog) ---
def generate_study_material(text_input, pdf_file, url_input, output_type):
    if not api_key:
        return "⚠️ Walang API Key. Pakisuri ang Render Environment Variables mo.", None, None, gr.update(visible=False), gr.update(visible=False)
    
    genai.configure(api_key=api_key)
        model = genai.GenerativeModel('gemini-1.5-flash') 
    
    source_text = text_input
    if pdf_file is not None:
        source_text += "\n" + extract_pdf_text(pdf_file.name)
    if url_input:
        source_text += "\n" + fetch_url_text(url_input)
        
    if not source_text.strip():
        return "⚠️ Maglagay muna ng text notes, mag-upload ng PDF, o maglagay ng URL link.", None, None, gr.update(visible=False), gr.update(visible=False)

    # Updated Prompts to force Tagalog output
    if output_type == "Reviewer (Study Notes)":
        prompt = f"Gumawa ng komprehensibong study reviewer sa wikang Tagalog o Taglish (depende kung ano ang mas natural). Gumamit ng malinaw na headings, key concepts, at bullet points base sa materyal na ito:\n\n{source_text[:15000]}"
    elif output_type == "Multiple Choice Quiz":
        prompt = f"Gumawa ng 10-question multiple-choice quiz sa wikang Tagalog base sa materyal na ito. Ilagay ang Answer Key (Mga Tamang Sagot) sa pinakadulo.\n\n{source_text[:15000]}"
    elif output_type == "Interactive Flashcards":
         prompt = f"Kumuha ng 10 mahahalagang termino at ang kanilang mga kahulugan mula sa text na ito. Ang mga kahulugan ay dapat nakasulat sa wikang Tagalog. KAILANGAN mong i-output ito ng EKSAKTO bilang isang JSON array ng mga objects, tulad nito: [{{\"front\": \"term\", \"back\": \"definition\"}}, ...]. Huwag magsama ng anumang ibang salita o markdown.\n\n{source_text[:15000]}"

    try:
        response = model.generate_content(prompt)
        generated_text = response.text.strip()
        
        if output_type == "Interactive Flashcards":
            if generated_text.startswith("```json"):
                generated_text = generated_text[7:-3]
            if generated_text.startswith("```"):
                generated_text = generated_text[3:-3]
                
            try:
                flashcard_data = json.loads(generated_text)
                return "✨ Ready na ang flashcards mo! ✨", None, None, gr.update(visible=True, value=flashcard_data), gr.update(visible=False)
            except json.JSONDecodeError:
                return f"Sablay sa paggawa ng flashcards. Eto ang output ng AI: {generated_text}", None, None, gr.update(visible=False), gr.update(visible=False)

        else:
            pdf_path = create_pdf(generated_text, "reviewer_ko.pdf")
            docx_path = create_docx(generated_text, "reviewer_ko.docx")
            return generated_text, pdf_path, docx_path, gr.update(visible=False), gr.update(visible=True)
    
    except Exception as e:
        return f"May error: {str(e)}", None, None, gr.update(visible=False), gr.update(visible=False)

# --- Flashcard State Management ---
def update_card(state, index, show_back):
    if not state:
        return "Walang flashcards.", ""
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

# --- TAGALOG USER INTERFACE ---
custom_theme = gr.themes.Soft(
    primary_hue="indigo", 
    secondary_hue="blue",
).set(
    button_primary_background_fill="*primary_500",
    button_primary_background_fill_hover="*primary_600",
    button_primary_text_color="white",
)

with gr.Blocks(theme=custom_theme) as app:
    # Header area
    with gr.Row():
        gr.Markdown("<center><h1> 🧠 Smart Study Buddy </h1></center>")
    with gr.Row():
        gr.Markdown("<center><p style='color: gray; font-size: 16px;'>I-convert ang iyong notes, PDFs, at web articles papuntang flashcards o quiz in seconds!</p></center>")
    
    flashcard_state = gr.State([])
    current_index = gr.State(0)
    is_flipped = gr.State(False)

    with gr.Row():
        # LEFT COLUMN - Inputs
        with gr.Column(scale=1):
            gr.Markdown("### 📚 1. Ano'ng pag-aaralan natin ngayon?")
            
            with gr.Tabs():
                with gr.TabItem("📝 I-paste ang Notes"):
                    text_in = gr.Textbox(label="", placeholder="I-paste ang mga notes, definitions, o lectures mo dito...", lines=6)
                with gr.TabItem("📄 Mag-upload ng PDF"):
                    file_in = gr.File(label="Pumili ng File", file_types=[".pdf"])
                with gr.TabItem("🌐 Web Link"):
                    url_in = gr.Textbox(label="", placeholder="https://...")
            
            gr.Markdown("### 🎯 2. Piliin ang format")
            output_type = gr.Radio(
                ["Reviewer (Study Notes)", "Multiple Choice Quiz", "Interactive Flashcards"], 
                label="", 
                value="Interactive Flashcards"
            )
            
            submit_btn = gr.Button("✨ Gumawa ng Magic ✨", variant="primary", size="lg")
            
        # RIGHT COLUMN - Outputs
        with gr.Column(scale=1):
            gr.Markdown("### 🚀 Ang Iyong Reviewer")
            
            # Standard Text Output
            with gr.Column(visible=False) as standard_output_col:
                text_out = gr.Textbox(label="Resulta", lines=12)
                with gr.Row():
                    pdf_out = gr.File(label="I-download as PDF")
                    docx_out = gr.File(label="I-download as DOCX")
                    
            # Interactive Flashcard Output
            with gr.Column(visible=False) as flashcard_col:
                with gr.Group():
                    card_front = gr.Textbox(label="Termino / Tanong", text_align="center", lines=2)
                    card_back = gr.Textbox(label="Kahulugan / Sagot", text_align="center", value="?", lines=4)
                
                with gr.Row():
                    flip_btn = gr.Button("🔄 I-flip ang Card", size="lg")
                    next_btn = gr.Button("Next Card ➡️", size="lg")

    # --- Event Wiring ---
    submit_btn.click(
        fn=generate_study_material,
        inputs=[text_in, file_in, url_in, output_type],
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

app.launch(server_name="0.0.0.0", server_port=int(os.environ.get("PORT", 10000)))
