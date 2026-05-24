import ee
from datetime import datetime, timedelta
from dataclasses import dataclass

@dataclass
class ResultadoColeta:
    colecao: ee.ImageCollection
    janela_dias: int # Quantos dias a janela precisou ter para achar dados comparativos
    n_imagens: int # Quantas imagens foram encontradas
    orbita: str # ASCENDING ou DESCENDING

def _detectar_orbita_dominante(regiao: ee.Geometry, inicio: str, fim: str) -> str:
    # Usa janela de 6 meses para detecção — mais confiável que a janela do evento
    from datetime import datetime, timedelta
    centro = datetime.strptime(inicio, "%Y-%m-%d") + (
        datetime.strptime(fim, "%Y-%m-%d") - datetime.strptime(inicio, "%Y-%m-%d")
    ) / 2
    inicio_amplo = (centro - timedelta(days=180)).strftime("%Y-%m-%d")
    fim_amplo = (centro + timedelta(days=180)).strftime("%Y-%m-%d")

    asc = (
        ee.ImageCollection('COPERNICUS/S1_GRD')
        .filterBounds(regiao)
        .filterDate(inicio_amplo, fim_amplo)
        .filter(ee.Filter.eq('instrumentMode', 'IW'))
        .filter(ee.Filter.eq('orbitProperties_pass', 'ASCENDING'))
        .size().getInfo()
    )
    desc = (
        ee.ImageCollection('COPERNICUS/S1_GRD')
        .filterBounds(regiao)
        .filterDate(inicio_amplo, fim_amplo)
        .filter(ee.Filter.eq('instrumentMode', 'IW'))
        .filter(ee.Filter.eq('orbitProperties_pass', 'DESCENDING'))
        .size().getInfo()
    )

    print(f"[ORBITA] ASC={asc} DESC={desc} janela={inicio_amplo}→{fim_amplo}")

    # Fallback DESCENDING — melhor cobertura no sul do Brasil e maioria do hemisfério sul
    if asc == 0 and desc == 0:
        return 'DESCENDING'
    return 'ASCENDING' if asc > desc else 'DESCENDING'




def buscar_colecao_adaptativa(
    regiao, data_centro, eh_baseline=False,
    janela_inicial_dias=30, max_tentativas=4, orbita=None
):
    """
    Busca imagens SAR alargando a janela progressivamente se não encontrar dados.
    
    - Para a coleção ATUAL: janela centrada na data do evento
    - Para a BASELINE: janela anterior ao evento (90–120 dias antes)
    - Se orbita não for passada, detecta automaticamente na primeira busca
    
    Retorna None se mesmo com janela máxima não houver dados.
    """
    if orbita is None:
        ano_inicio = (data_centro - timedelta(days=365)).strftime("%Y-%m-%d")
        ano_fim = (data_centro + timedelta(days=30)).strftime("%Y-%m-%d")
        orbita = _detectar_orbita_dominante(regiao, ano_inicio, ano_fim)
        print(f"[ORBITA] detectada={orbita} usando janela anual")

    if eh_baseline:
        # Busca a imagem mais recente ANTES do evento (mínimo 30 dias de distância)
        # Sem restrição sazonal — priorizamos proximidade temporal sobre sazonalidade
        # quando a cobertura é esparsa
        inicio_dt = data_centro - timedelta(days=730)
        fim_dt    = data_centro - timedelta(days=30)

        inicio = inicio_dt.strftime("%Y-%m-%d")
        fim    = fim_dt.strftime("%Y-%m-%d")

        print(f"[COLETA] baseline: buscando imagem mais próxima em {inicio}→{fim}")

        colecao = (
            ee.ImageCollection('COPERNICUS/S1_GRD')
            .filterBounds(regiao)
            .filterDate(inicio, fim)
            .filter(ee.Filter.eq('instrumentMode', 'IW'))
            .filter(ee.Filter.listContains('transmitterReceiverPolarisation', 'VV'))
            .filter(ee.Filter.listContains('transmitterReceiverPolarisation', 'VH'))
            .filter(ee.Filter.eq('orbitProperties_pass', orbita))
            .select(['VV', 'VH'])
            .sort('system:time_start', False)  # mais recente primeiro
            .limit(3)                           # pega as 3 mais próximas do evento
        )

        n = colecao.size().getInfo()
        print(f"[COLETA] baseline: {n} imagens encontradas")

        if n > 0:
            # Pega a data da imagem mais recente para logar
            datas = colecao.aggregate_array('system:time_start').getInfo()
            import datetime as dt
            data_baseline = dt.datetime.fromtimestamp(datas[0]/1000).strftime('%Y-%m-%d')
            print(f"[COLETA] baseline mais recente: {data_baseline}")

            return ResultadoColeta(
                colecao=colecao,
                janela_dias=(data_centro - dt.datetime.fromtimestamp(datas[0]/1000)).days,
                n_imagens=n,
                orbita=orbita
            )
        return None

    # Coleção atual — mantém busca adaptativa
    for tentativa in range(max_tentativas):
        janela = janela_inicial_dias * (2 ** tentativa)
        metade = janela // 2

        inicio_dt = data_centro - timedelta(days=metade)
        fim_dt    = data_centro + timedelta(days=metade)

        inicio = inicio_dt.strftime("%Y-%m-%d")
        fim    = fim_dt.strftime("%Y-%m-%d")

        print(f"[COLETA] tentativa={tentativa} baseline=False janela={janela}d periodo={inicio}→{fim}")

        colecao = (
            ee.ImageCollection('COPERNICUS/S1_GRD')
            .filterBounds(regiao)
            .filterDate(inicio, fim)
            .filter(ee.Filter.eq('instrumentMode', 'IW'))
            .filter(ee.Filter.listContains('transmitterReceiverPolarisation', 'VV'))
            .filter(ee.Filter.listContains('transmitterReceiverPolarisation', 'VH'))
            .filter(ee.Filter.eq('orbitProperties_pass', orbita))
            .select(['VV', 'VH'])
        )

        n = colecao.size().getInfo()
        print(f"[COLETA] imagens encontradas: {n}")

        if n > 0:
            return ResultadoColeta(
                colecao=colecao,
                janela_dias=janela,
                n_imagens=n,
                orbita=orbita
            )

    return None