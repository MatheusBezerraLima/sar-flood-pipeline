import ee
import uvicorn
from fastapi import FastAPI, HTTPException, Query
from datetime import datetime
from google.oauth2 import service_account
import os

from .coleta import buscar_colecao_adaptativa
from .processamento import calcular_mapa_enchente

app = FastAPI(
    title="Flood Intel API",
    description="Detecção de enchentes via radar SAR Sentinel-1 e Google Earth Engine",
    version="3.0.0"
)

def inicializar_gee():
    credenciais = service_account.Credentials.from_service_account_file(
        os.getenv("GEE_CREDENTIALS_PATH", "gee-credentials.json"),
        scopes=["https://www.googleapis.com/auth/earthengine"]
    )
    ee.Initialize(
        credentials=credenciais,
        project=os.getenv("GEE_PROJECT_ID", "sar-flood-pipeline-497200")
    )

@app.on_event("startup")
def startup_event():
    inicializar_gee()

@app.get("/analisar-risco")
def analisar_risco(
    lat: float = Query(..., ge=-90, le=90, description="Latitude"),
    lon: float = Query(..., ge=-180, le=180, description="Longitude"),
    data_analise: str = Query("2024-01-15", description="Data no formato YYYY-MM-DD"),
    raio_km: int = Query(3, ge=1, le=20, description="Raio de análise em km")
):
    try:
        data_evento = datetime.strptime(data_analise, "%Y-%m-%d" )
    except ValueError:
        raise HTTPException(status_code=400, detail="FOrmato de data inválido. Use YYYY-MM-DD.")
    
    ponto = ee.Geometry.Point([lon, lat])
    regiao = ponto.buffer(raio_km * 1000)
    
    # Coleta adaptativa — nunca retorna 404 por janela temporal pequena
    resultado_atual = buscar_colecao_adaptativa(regiao, data_evento, eh_baseline=False)
    if resultado_atual is None:
        raise HTTPException(
            status_code=404,
            detail={
                "mensagem": "Sem cobertura SAR para esta região.",
                "sugestao": "O Sentinel-1 não cobre todas as regiões do globo. Verifique a cobertura em https://sentinel.esa.int/web/sentinel/missions/sentinel-1/observation-scenario"
            }
        )
    
    resultado_base = buscar_colecao_adaptativa( regiao, data_evento, eh_baseline=True, orbita=resultado_atual.orbita)
    
    if resultado_base is None:
        raise HTTPException(
            status_code=404,
            detail={
                "mensagem": "Sem dados de referência histórica para esta região.",
                "sugestao": "Tente uma data mais recente (após 2017) ou uma região com mais cobertura SAR."
            }
        )
    
    img_atual = resultado_atual.colecao.mosaic().clip(regiao)
    img_base = resultado_base.colecao.mosaic().clip(regiao)

    resultado = calcular_mapa_enchente(img_atual, img_base, regiao, resultado_atual, resultado_base, raio_km=raio_km)

    return {
        "status": "sucesso",
        "coordenadas_analisadas": {"latitude": lat, "longitude": lon, "raio_km": raio_km},
        "data_analise": data_analise,
        "metricas": {
            "risco_inundacao": resultado.risco,
            "area_alagada_hectares": resultado.area_hectares,
        },
        "confianca": {
            "nivel": resultado.nivel_confianca,
            "descricao": resultado.motivo_confianca,
            "threshold_vv_db": resultado.threshold_usado,
            "orbita_utilizada": resultado_atual.orbita,
            "aviso_cobertura": resultado_base.janela_dias > 180 and "Baseline distante do evento — região com cobertura SAR esparsa. Resultado indicativo." or None
        },
        "dados_espaciais": {
            "mapa_anomalia_url": resultado.mapa_url
        }
    }

if __name__ == "__main__":
    uvicorn.run("motor_sar.main:app", host="0.0.0.0", port=8000, reload=True)

