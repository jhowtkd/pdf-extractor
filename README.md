# PDF Extractor Service

Microserviço Python para extração avançada de PDFs com suporte a OCR, tabelas e imagens.

## Requisitos

- Python 3.11+
- Docling para parsing de PDF
- FastAPI para API REST

## Instalação Local

```bash
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

## Deploy Railway

```bash
railway up
```

## Endpoint

`POST /extract` - Extrai texto, tabelas e imagens de um PDF

### Request
- `Content-Type: multipart/form-data`
- `file`: arquivo PDF

### Response
```json
{
  "success": true,
  "data": {
    "text": "...",
    "tables": [...],
    "images": [...],
    "metadata": {...}
  }
}
```
