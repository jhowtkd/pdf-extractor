"""
PDF Extractor Service - Lightweight Version
Usando PyMuPDF + pytesseract (em vez de Docling)
Suporta OCR básico e extração de tabelas
"""

import io
import logging
import time

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

import fitz  # PyMuPDF
import pytesseract
from PIL import Image

# Logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Constants
VERSION = "2.0.1"
OCR_LANGUAGE = "por+eng"
MIN_TEXT_LENGTH_FOR_OCR = 50
OCR_MAX_IMAGE_DESCRIPTION_LENGTH = 500


class TableData(BaseModel):
    page: int
    headers: list[str]
    rows: list[list[str]]


class ImageData(BaseModel):
    page: int
    description: str
    type: str


class DocumentMetadata(BaseModel):
    pages: int
    has_ocr: bool
    processing_time_ms: int


class ExtractedDocument(BaseModel):
    text: str
    tables: list[TableData]
    images: list[ImageData]
    metadata: DocumentMetadata


class ExtractResponse(BaseModel):
    success: bool
    data: ExtractedDocument | None = None
    error: str | None = None


app = FastAPI(
    title="PDF Extractor Service",
    description="Extração de PDFs com OCR usando PyMuPDF + Tesseract",
    version=VERSION,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def perform_ocr(image: Image.Image) -> str:
    """Executa OCR em uma imagem PIL usando Tesseract."""
    try:
        return pytesseract.image_to_string(image, lang=OCR_LANGUAGE).strip()
    except Exception as e:
        logger.error("Erro OCR: %s", e)
        return ""


def extract_text_from_page(page: fitz.Page) -> str:
    """Extrai texto de uma página usando PyMuPDF"""
    text = page.get_text("text")
    return text.strip()


def extract_text_via_ocr(page: fitz.Page, page_num: int) -> str:
    """Extrai texto via OCR quando página é imagem/escaneada"""
    try:
        # Renderiza página como imagem
        pix = page.get_pixmap(dpi=150)
        img_data = pix.tobytes("png")
        img = Image.open(io.BytesIO(img_data))
        return perform_ocr(img)
    except Exception as e:
        logger.error("Erro OCR página %d: %s", page_num, e)
        return ""


def extract_tables_simple(page: fitz.Page, page_num: int) -> list[TableData]:
    """Tenta extrair tabelas simples da página"""
    tables = []
    try:
        # PyMuPDF pode detectar estruturas tabulares
        tabs = page.find_tables()
        if tabs and tabs.tables:
            for tab in tabs.tables:
                df = tab.to_pandas()
                if df is not None and not df.empty:
                    tables.append(
                        TableData(
                            page=page_num,
                            headers=list(df.columns.astype(str)),
                            rows=[[str(cell) for cell in row] for row in df.values],
                        )
                    )
    except Exception as e:
        logger.warning("Aviso tabelas página %d: %s", page_num, e)
    return tables


def extract_images_ocr(page: fitz.Page, page_num: int) -> list[ImageData]:
    """Extrai e processa imagens da página via OCR"""
    images = []
    try:
        img_list = page.get_images()
        for img in img_list:
            try:
                xref = img[0]
                pix = fitz.Pixmap(page.parent, xref)

                if pix.n > 4:  # CMYK
                    pix = fitz.Pixmap(fitz.csRGB, pix)

                img_data = pix.tobytes("png")
                pil_img = Image.open(io.BytesIO(img_data))

                # OCR na imagem
                text = perform_ocr(pil_img)

                if text:
                    images.append(
                        ImageData(
                            page=page_num,
                            description=text[:OCR_MAX_IMAGE_DESCRIPTION_LENGTH],
                            type="embedded_image",
                        )
                    )
            except Exception as e:
                logger.error("Erro imagem em página %d: %s", page_num, e)
    except Exception as e:
        logger.error("Erro extração imagens página %d: %s", page_num, e)

    return images


@app.get("/health")
async def health_check():
    """Health check endpoint"""
    return {"status": "healthy", "version": VERSION, "engine": "pymupdf+tesseract"}


@app.post("/extract", response_model=ExtractResponse)
async def extract_pdf(file: UploadFile = File(...)):
    """Extrai texto, tabelas e imagens de um PDF"""
    start_time = time.time()

    if not file.filename:
        raise HTTPException(status_code=400, detail="Nome do arquivo não fornecido")

    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Envie um arquivo PDF")

    try:
        content = await file.read()
        if len(content) == 0:
            raise HTTPException(status_code=400, detail="Arquivo vazio")

        # Abre PDF com PyMuPDF
        doc = fitz.open(stream=content, filetype="pdf")
        page_count = len(doc)  # Capture page count strictly before any processing

        all_text = []
        all_tables = []
        all_images = []
        has_ocr = False

        for page_num in range(page_count):
            page = doc[page_num]

            # Extrai texto direto
            text = extract_text_from_page(page)

            # Se pouco texto, tenta OCR
            if len(text) < MIN_TEXT_LENGTH_FOR_OCR:
                ocr_text = extract_text_via_ocr(page, page_num + 1)
                if ocr_text:
                    text = ocr_text
                    has_ocr = True

            if text:
                all_text.append(f"## Página {page_num + 1}\n\n{text}")

            # Extrai tabelas
            tables = extract_tables_simple(page, page_num + 1)
            all_tables.extend(tables)

            # Extrai texto de imagens via OCR
            images = extract_images_ocr(page, page_num + 1)
            all_images.extend(images)

        doc.close()

        processing_time = int((time.time() - start_time) * 1000)

        return ExtractResponse(
            success=True,
            data=ExtractedDocument(
                text="\n\n".join(all_text),
                tables=all_tables,
                images=all_images,
                metadata=DocumentMetadata(
                    pages=page_count,
                    has_ocr=has_ocr,
                    processing_time_ms=processing_time,
                ),
            ),
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error("Erro ao processar PDF: %s", e)
        return ExtractResponse(success=False, error=f"Erro ao processar PDF: {str(e)}")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
