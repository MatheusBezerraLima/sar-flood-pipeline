# Roda isso como um script Python separado (fora do Docker)
# Salva como debug_cobertura.py na raiz do projeto
import ee
from google.oauth2 import service_account

credenciais = service_account.Credentials.from_service_account_file(
    'gee-credentials.json',
    scopes=['https://www.googleapis.com/auth/earthengine']
)
ee.Initialize(credentials=credenciais, project='sar-flood-pipeline-497200')

ponto = ee.Geometry.Point([-51.6245, -30.0882])
regiao = ponto.buffer(15000)

colecao = (
    ee.ImageCollection('COPERNICUS/S1_GRD')
    .filterBounds(regiao)
    .filterDate('2021-01-01', '2024-12-31')
    .filter(ee.Filter.eq('instrumentMode', 'IW'))
    .filter(ee.Filter.eq('orbitProperties_pass', 'DESCENDING'))
    .select(['VV'])
)

datas = colecao.aggregate_array('system:time_start').getInfo()
import datetime
datas_formatadas = sorted([
    datetime.datetime.fromtimestamp(d/1000).strftime('%Y-%m-%d') 
    for d in datas
])

print(f"Total de imagens DESCENDING (2021-2024): {len(datas_formatadas)}")
for d in datas_formatadas:
    print(d)