FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# Recherche dans les documents officiels (modèle E5) : facultative, environ 1 Go de plus. torch en version CPU :
# la version par défaut embarque CUDA (plusieurs Go).
ARG INSTALL_RAG=false
COPY requirements-rag.txt .
RUN if [ "$INSTALL_RAG" = "true" ]; then \
      pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu && \
      pip install --no-cache-dir -r requirements-rag.txt; \
    fi
# Message vocal (Whisper) : facultatif
ARG INSTALL_AUDIO=false
COPY requirements-audio.txt .
RUN if [ "$INSTALL_AUDIO" = "true" ]; then pip install --no-cache-dir -r requirements-audio.txt; fi
COPY . .
EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && python -m scripts.seed && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
