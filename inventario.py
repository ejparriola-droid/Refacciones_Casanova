import streamlit as st
import pandas as pd
import requests
import unicodedata
import re
from io import BytesIO

# REFACCIONES CASANOVA - INVENTARIO VEHICULAR

def normalizar_columna(valor):
    valor = unicodedata.normalize('NFKD', str(valor).strip().upper())
    valor = ''.join(c for c in valor if not unicodedata.combining(c))
    return re.sub(r'[^A-Z0-9]+', '_', valor).strip('_')


def normalizar_serie(valor):
    if pd.isna(valor):
        return ''
    valor = str(valor).strip().upper()
    if valor in ('N/A', 'NA', 'NAN', 'NONE', 'NULL'):
        return ''
    return re.sub(r'\s+', '', valor)


@st.cache_data(ttl=900, show_spinner=False)
def descargar_inventario(url):
    respuesta = requests.get(url, timeout=(10, 90))
    respuesta.raise_for_status()
    if not respuesta.content:
        raise ValueError('El archivo de inventario está vacío.')
    df = pd.read_excel(BytesIO(respuesta.content), dtype=str, engine='openpyxl')
    if df.empty:
        raise ValueError('El inventario no contiene registros.')
    return df


EQUIVALENCIAS = {
    'serie': ['SERIE', 'VIN', 'NUMERO_DE_SERIE', 'NUMERO_SERIE', 'NO_SERIE'],
    'placa': ['PLACAS', 'PLACA', 'MATRICULA'],
    'marca': ['MARCA'],
    'linea': ['LINEA', 'SUBMARCA'],
    'modelo': ['MODELO', 'ANO_MODELO'],
    'unidad_negocio': ['UNIDAD_DE_NEGOCIO', 'UNIDAD_NEGOCIO', 'UNIDAD_NEGOCIO_ACTUAL'],
    'nombre_cliente': ['NOMBRE_CLIENTE', 'NOMBRE_DEL_CLIENTE', 'CLIENTE'],
    'almacen': ['ALMACEN'],
    'estatus': ['ESTATUS'],
    'subestatus': ['SUBESTATUS', 'SUB_ESTATUS', 'SUBSTATUS', 'SUB_STATUS'],
}


def preparar_inventario(df):
    df = df.copy()
    df.columns = [normalizar_columna(c) for c in df.columns]
    resultado = pd.DataFrame(index=df.index)
    faltantes = []
    for destino, opciones in EQUIVALENCIAS.items():
        origen = next((c for c in opciones if c in df.columns), None)
        if origen is not None:
            resultado[destino] = df[origen]
        elif destino == 'serie':
            raise ValueError('No se encontró la columna Serie en el inventario vehicular.')
        else:
            resultado[destino] = ''
            faltantes.append(destino)
    resultado = resultado.fillna('')
    resultado['serie'] = resultado['serie'].apply(normalizar_serie)
    resultado = resultado[resultado['serie'] != ''].copy().drop_duplicates()
    duplicados = resultado['serie'].duplicated(keep=False)
    series_duplicadas = resultado.loc[duplicados, 'serie'].unique().tolist()
    resultado = resultado.loc[~duplicados].copy().reset_index(drop=True)
    resultado.attrs['campos_faltantes'] = faltantes
    return resultado, series_duplicadas


def obtener_inventario(forzar=False):
    etapa = 'CONFIGURACION'
    try:
        url = st.secrets['INVENTARIO_URL']
        if not isinstance(url, str) or not url.strip():
            raise ValueError('URL no configurada')
        url = url.strip()
        if not url.startswith(('http://', 'https://')):
            raise ValueError('Formato de URL incorrecto')
        if forzar:
            etapa = 'CACHE'
            descargar_inventario.clear(url)
        etapa = 'DESCARGA / EXCEL'
        df = descargar_inventario(url)
        etapa = 'COLUMNAS'
        inventario, duplicados = preparar_inventario(df)
        mensaje = f'Inventario consultado correctamente: {len(inventario):,} vehículos.'
        if duplicados:
            mensaje += f' Se excluyeron {len(duplicados)} series con información duplicada.'
        if inventario.attrs.get('campos_faltantes'):
            mensaje += ' Encabezados no reconocidos: ' + ', '.join(inventario.attrs['campos_faltantes']) + '.'
        return inventario, mensaje, True
    except requests.exceptions.Timeout:
        diagnostico = 'TIMEOUT: La API no respondió dentro del tiempo de espera.'
    except requests.exceptions.HTTPError as error:
        codigo = error.response.status_code if error.response is not None else 'Desconocido'
        diagnostico = f'HTTP: El servidor respondió con código {codigo}.'
    except requests.exceptions.ConnectionError:
        diagnostico = 'CONEXION: Streamlit no pudo establecer comunicación con el servidor del inventario.'
    except requests.exceptions.RequestException:
        diagnostico = 'SOLICITUD: Error durante la petición HTTP.'
    except Exception as error:
        diagnostico = f'{etapa}: {type(error).__name__}'
    return (pd.DataFrame(columns=list(EQUIVALENCIAS)),
            'No fue posible consultar el inventario vehicular. Las refacciones siguen disponibles. '
            f'Diagnóstico: {diagnostico}', False)


def buscar_vehiculo(serie, inventario):
    serie = normalizar_serie(serie)
    if not serie or inventario.empty:
        return None
    resultado = inventario[inventario['serie'] == serie]
    if resultado.empty:
        return None
    return resultado.iloc[0].to_dict()
