import ee
from dataclasses import dataclass

@dataclass
class ResultadoProcessamento:
    area_hectares: float
    risco: str
    nivel_confianca: str      # ALTO / MÉDIO / BAIXO
    motivo_confianca: str     # explicação legível para o usuário
    threshold_usado: float    # valor de Otsu calculado (transparência)
    mapa_url: str

def _calcular_threshold_otsu(imagem: ee.Image, regiao: ee.Geometry, banda: str = 'VV') -> float:
    """
    Calcula o threshold de Otsu para separar água de terra.
    
    Otsu encontra o ponto de corte que MAXIMIZA a variância entre as duas classes
    (água e terra seca):
    - Água em região costeira tem backscatter diferente de água em campo aberto
    - Vegetação alagada tem comportamento diferente de solo nu alagado
    - Condições de vento alteram o retorno da água
    """

    histograma = imagem.select(banda).reduceRegion(
        reducer=ee.Reducer.histogram(255, 0.5),
        geometry= regiao,
        scale=100,
        maxPixels=1e10,
        bestEffort=True
    ).get(banda)

     # Algoritmo de Otsu em Python puro (mais barato que fazer no GEE)
    hist = ee.Dictionary(histograma)
    counts = ee.Array(hist.get('histogram'))
    means = ee.Array(hist.get('bucketMeans'))

    size = means.length().get([0])
    total = counts.reduce(ee.Reducer.sum(), [0]).get([0])
    sum_total = means.multiply(counts).reduce(ee.Reducer.sum(), [0]).get([0])

    best_threshold = means.get([0])

    counts_list = counts.getInfo()
    means_list = means.getInfo()
    total_val = sum(counts_list)

    if total_val == 0:
        return -16.0

    sum_bg = 0.0
    weight_bg = 0.0
    best_variance = 0.0
    best_thresh = means_list[0]
    sum_all = sum(m * c for m, c in zip(means_list, counts_list))

    for i, (mean, count) in enumerate(zip(means_list, counts_list)):
        weight_bg += count
        if weight_bg == 0 or weight_bg == total_val:
            continue

        sum_bg += mean * count
        weight_fg = total_val - weight_bg
        mean_bg = sum_bg / weight_bg
        mean_fg = (sum_all - sum_bg) / weight_fg

        variance = weight_bg * weight_fg * (mean_bg - mean_fg) ** 2

        if variance > best_variance:
            best_variance = variance
            best_thresh = mean

    return best_thresh

def calcular_mapa_enchente(
    img_atual: ee.Image,
    img_base: ee.Image,
    regiao: ee.Geometry,
    resultado_coleta_atual,
    resultado_coleta_base,
    raio_km: int = 3
) -> ResultadoProcessamento:
    
    img_atual_filtrada = img_atual.focal_median(100, 'circle', 'meters')
    img_base_filtrada = img_base.focal_median(100, 'circle', 'meters')

    # Threshold de Otsu separado para cada banda
    threshold_vv = min(_calcular_threshold_otsu(img_base_filtrada, regiao, 'VV'), -14.0)
    threshold_vh = min(_calcular_threshold_otsu(img_base_filtrada, regiao, 'VH'), -22.0)

    print(f"[OTSU] threshold VV={threshold_vv:.2f} dB  VH={threshold_vh:.2f} dB")

    # Água aberta: VV baixo (superfície lisa reflete para longe do radar)
    agua_vv_atual = img_atual_filtrada.select('VV').lt(threshold_vv)
    agua_vv_base  = img_base_filtrada.select('VV').lt(threshold_vv)

    # Vegetação alagada: VH baixo (volume de espalhamento cai quando raízes ficam submersas)
    agua_vh_atual = img_atual_filtrada.select('VH').lt(threshold_vh)
    agua_vh_base  = img_base_filtrada.select('VH').lt(threshold_vh)

    # União: detecta tanto água aberta quanto vegetação alagada
    agua_atual = agua_vv_atual.Or(agua_vh_atual)
    agua_base  = agua_vv_base.Or(agua_vh_base)

    # Mudança: água hoje E terra na baseline
    mapa_enchente = agua_atual.eq(1).And(agua_base.eq(0)).rename('flood')

    estatisticas = (
        mapa_enchente
        .multiply(ee.Image.pixelArea())
        .reduceRegion(
            reducer=ee.Reducer.sum(),
            geometry=regiao,
            scale=100,
            maxPixels=1e13,
            bestEffort=True
        )
        .getInfo()
    )

    area_m2 = estatisticas.get('flood', 0) or 0
    area_hectares = round(area_m2 / 10000, 2)

    area_regiao_ha = (raio_km * 1000) ** 2 * 3.14159 / 10000
    percentual_alagado = (area_hectares / area_regiao_ha) * 100

    print(f"[AREA] {area_hectares}ha alagados ({percentual_alagado:.2f}% da região)")

    if percentual_alagado > 10 or area_hectares > 25:
        risco = "CRÍTICO"
    elif percentual_alagado > 3 or area_hectares > 5:
        risco = "MÉDIO"
    else:
        risco = "BAIXO"

    n_atual = resultado_coleta_atual.n_imagens
    n_base  = resultado_coleta_base.n_imagens
    janela_alargou = (
        resultado_coleta_atual.janela_dias > 30 or
        resultado_coleta_base.janela_dias > 30
    )

    if n_atual >= 3 and n_base >= 3 and not janela_alargou:
        nivel_confianca = "ALTO"
        motivo = f"{n_atual} imagens atuais, {n_base} de baseline, janela padrão"
    elif n_atual >= 1 and n_base >= 1:
        nivel_confianca = "MÉDIO"
        motivo = f"Janela alargada para {max(resultado_coleta_atual.janela_dias, resultado_coleta_base.janela_dias)} dias para encontrar dados"
    else:
        nivel_confianca = "BAIXO"
        motivo = "Dados escassos — resultado indicativo apenas"

    mapa_url = mapa_enchente.getThumbUrl({
        'bands': ['flood'],
        'min': 0, 'max': 1,
        'palette': ['000000', 'FF4444'],
        'dimensions': 800,
        'region': regiao.getInfo()
    })

    return ResultadoProcessamento(
        area_hectares=area_hectares,
        risco=risco,
        nivel_confianca=nivel_confianca,
        motivo_confianca=motivo,
        threshold_usado=round(threshold_vv, 2),
        mapa_url=mapa_url
    )