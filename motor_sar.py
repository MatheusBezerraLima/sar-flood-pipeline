from fastapi import FastAPI, HTTPException 
import ee 
import uvicorn
from datetime import datetime, timedelta

app = FastAPI(
    title="Motor SAR - Detecção de Enchentes",
    description="API RESTFul para processamento de matrizes de radas Sentinel-1",
    version="1.0.0"
)

def inicializar_gee():
    print(f'Iniciando a conexão com a nuvem do Earth Engine...')

    projeto_id = 'sar-flood-pipeline-497200'

    try:
        ee.Initialize(project=projeto_id)
        print("Conexão estabelecida com sucesso usando credencias salvas!")
    except Exception as e:
        ee.Authenticate()
        ee.Initialize(project=projeto_id)
        print("Autenticação concluída e conexão estabelecida!")

@app.on_event("startup")
def startup_event():
    inicializar_gee()

@app.get("/analisar-risco")
def analisar_risco(lat: float, lon: float):
    try:
        ponto_interesse = ee.Geometry.Point([lon, lat])

        colecao_sar = (ee.ImageCollection('COPERNICUS/S1_GRD')
                       .filterBounds(ponto_interesse)
                       .filterDate('2024-01-01', '2024-01-31')
                       .filter(ee.Filter.listContains('transmitterReceiverPolarisation', 'VV'))
                       .filter(ee.Filter.eq('instrumentMode', 'IW')))

        quantidade = colecao_sar.size().getInfo()

        if quantidade == 0:
            raise HTTPException(status_code=404, detail="Nenhuma matriz de radar encontrada para esta região.")
        
        imagem_bruta = colecao_sar.first()
        imagem_limpa = imagem_bruta.focal_median(50, 'circle', 'meters')
        mapa_binario = imagem_limpa.lt(-16)

        # 4. Geração de Links
        vis_limpa = {'bands': ['VV'], 'min': -25, 'max': 0, 'dimensions': 800}
        vis_binaria = {'bands': ['VV'], 'min': 0, 'max': 1, 'palette': ['000000', '0000FF'], 'dimensions': 800}

        return {
            "status": "sucesso",
            "coordenadas_analisadas": {"latitude": lat, "longitude": lon},
            "matrizes_processadas": quantidade,
            "dados_especiais": {
                "mapa_limpo_url": imagem_limpa.getThumbUrl(vis_limpa),
                "mapa_inundacao_url": mapa_binario.getThumbUrl(vis_binaria)
            }
        }
    
    except Exception as e:
        # Devolve um erro 500 elegante caso o processamento falhe
        raise HTTPException(status_code=500, detail=str(e))


# --- PARA TESTES ---
def buscar_dados_radar():
    # Consulta o Sentinel-1 para uma região e período específicos.
    ponto_interesse = ee.Geometry.Point([-46.6333, -23.5505])

    print("Buscando matrizes da constelação Sentinel-1 (Radar SAR)...")

    colecao_sar = (ee.ImageCollection('COPERNICUS/S1_GRD')
                   .filterBounds(ponto_interesse)
                   .filterDate('2024-01-01', '2024-01-31')
                   .filter(ee.Filter.listContains('transmitterReceiverPolarisation', 'VV'))
                   .filter(ee.Filter.eq('instrumentMode', 'IW')))

    quantidade_imagens = colecao_sar.size().getInfo()
    print(f'Sucesso! Encontramos {quantidade_imagens} matrizes de radar cruzando esta região em janeiro de 2024.')
    return colecao_sar

def processar_sinais_sar(colecao_sar):
    print("\nAplicando matemática avançada de sinais (Filtro Speckle e Binarização)...")

    imagem_bruta = colecao_sar.first()

    # Filtro SPECKLE
    # Analisa um raio de 50 metros em redor de cada pixel para limpar o ruído
    imagem_limpa = imagem_bruta.focal_median(50, 'circle', 'meters')

    limiar = -16

    # O comando .lt() significa "less than" (menor que).
    # Se o pixel for menor que -16, vira 1 (Água). Se for maior, vira 0 (Terra Seca).
    mapa_binario = imagem_limpa.lt(limiar)

    # --- GERAR LINKS PARA VISUALIZAÇÃO ---

    # Parâmetros para a imagem limpa (escala de cinzentos)
    vis_limpa = {'bands': ['VV'], 'min': -25, 'max': 0, 'dimensions': 800}

    # Parâmetros para a imagem binarizada (Agora com a banda 'VV' especificada!)
    vis_binaria = {'bands': ['VV'], 'min': 0, 'max': 1, 'palette': ['000000', '0000FF'], 'dimensions': 800}

    url_limpa = imagem_limpa.getThumbUrl(vis_limpa)
    url_binaria = mapa_binario.getThumbUrl(vis_binaria)

    print("\n--- RESULTADOS DO PROCESSAMENTO ---")
    print("1. Matriz LIMPA (Sem o ruído Speckle - compare com a anterior):")
    print(url_limpa)
    print("\n2. Matriz BINARIZADA (O Produto Final: Água em Azul, Terra em Preto):")
    print(url_binaria)
    print("-----------------------------------\n")

def visualizar_ruido_speckle(colecao_sar):
    print("\nGerando a visualização da matriz bruta...")

    imagem_bruta = colecao_sar.first()

    parametros_vis = {
        'bands': ['VV'],
        'min': -25,
        'max': 0,
        'dimensions': 800 # Resolução da imagem (800x800 pixels)
    }

    url = imagem_bruta.getThumbUrl(parametros_vis)

    print("\n--- PASSO DE APRENDIZAGEM ---")
    print("O link abaixo no navegador para VER o ruído Speckle:")
    print(url)
    print("------------------------------\n")

if __name__ == "__main__":
    uvicorn.run("motor_sar:app", host="127.0.0.1", port=8000, reload=True)