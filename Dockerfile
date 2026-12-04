# Una imagen por servicio. Render inyecta PORT; en local usa 8000.
# APP se puede sobrescribir como variable de entorno en Render:
#   cms_api.main:app | interfaz_api.main:app | metricas_api.main:app
FROM python:3.12-slim
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ARG APP=cms_api.main:app
ENV APP=${APP}
CMD uvicorn ${APP} --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers
