
import streamlit as st
import pandas as pd
import requests
import unicodedata
import re

from io import BytesIO


# =====================================================
# REFACCIONES CASANOVA
# CONSULTA DE INVENTARIO VEHICULAR
# =====================================================


# =====================================================
# 1. NORMALIZAR ENCABEZADOS
# =====================================================

def normalizar_columna(valor):

    valor = str(valor).strip().upper()

    valor = unicodedata.normalize("NFKD", valor)

    valor = "".join(
        c for c in valor
        if not unicodedata.combining(c)
    )

    valor = re.sub(r"[^A-Z0-9]+", "_", valor)

    return valor.strip("_")


# =====================================================
# 2. NORMALIZAR SERIE
# =====================================================

def normalizar_serie(valor):

    if pd.isna(valor):
        return ""

    valor = str(valor).strip().upper()

    if valor in ("N/A", "NA", "NAN", "NONE", "NULL"):
        return ""

    return re.sub(r"\s+", "", valor)


# =====================================================
# 3. DESCARGAR INVENTARIO
# =====================================================

@st.cache_data(ttl=900, show_spinner=False)
def descargar_inventario(url):

    respuesta = requests.get(
        url,
        timeout=(10, 90)
    )

    respuesta.raise_for_status()

    if not respuesta.content:
        raise ValueError(
            "El archivo de inventario está vacío."
        )

    df = pd.read_excel(
        BytesIO(respuesta.content),
        dtype=str,
        engine="openpyxl"
    )

    if df.empty:
        raise ValueError(
            "El inventario no contiene registros."
        )

    return df


# =====================================================
# 4. IDENTIFICAR COLUMNAS
# =====================================================

def preparar_inventario(df):

    df = df.copy()

    df.columns = [
        normalizar_columna(c)
        for c in df.columns
    ]

    equivalencias = {

        "serie": [
            "SERIE",
            "VIN",
            "NUMERO_DE_SERIE",
            "NUMERO_SERIE",
            "NO_SERIE"
        ],

        "placa": [
            "PLACAS",
            "PLACA",
            "MATRICULA"
        ],

        "marca": [
            "MARCA"
        ],

        "linea": [
            "LINEA",
            "SUBMARCA"
        ],

        "modelo": [
            "MODELO",
            "ANO_MODELO"
        ],

        "version": [
            "VERSION"
        ],

        "tipo_vehiculo": [
            "TIPO_DE_VEHICULO",
            "TIPO_VEHICULO"
        ],

        "unidad_negocio": [
            "UNIDAD_DE_NEGOCIO",
            "UNIDAD_NEGOCIO",
            "UNIDAD_NEGOCIO_ACTUAL"
        ],

        "sucursal": [
            "SUCURSAL",
            "SUCURSAL_ACTUAL"
        ]

    }

    resultado = pd.DataFrame(index=df.index)

    for destino, opciones in equivalencias.items():

        origen = next(
            (c for c in opciones if c in df.columns),
            None
        )

        if origen is not None:

            resultado[destino] = df[origen]

        elif destino == "serie":

            raise ValueError(
                "No se encontró la columna Serie "
                "en el inventario vehicular."
            )

        else:

            resultado[destino] = ""

    resultado = resultado.fillna("")

    resultado["serie"] = (
        resultado["serie"]
        .apply(normalizar_serie)
    )

    resultado = resultado[
        resultado["serie"] != ""
    ].copy()

    # Eliminar registros completamente idénticos.

    resultado = resultado.drop_duplicates()

    # No asignar información ambigua a una serie.

    duplicados = resultado["serie"].duplicated(
        keep=False
    )

    series_duplicadas = (
        resultado.loc[duplicados, "serie"]
        .unique()
        .tolist()
    )

    resultado = resultado.loc[~duplicados].copy()

    resultado = resultado.reset_index(drop=True)

    return resultado, series_duplicadas



# =====================================================
# 5. OBTENER INVENTARIO VEHICULAR - DIAGNOSTICO
# =====================================================

def obtener_inventario(forzar=False):

    columnas = [
        "serie",
        "placa",
        "marca",
        "linea",
        "modelo",
        "version",
        "tipo_vehiculo",
        "unidad_negocio",
        "sucursal"
    ]

    etapa = "CONFIGURACION"

    try:

        url = st.secrets["INVENTARIO_URL"]

        if not isinstance(url, str) or not url.strip():
            raise ValueError("URL no configurada")

        url = url.strip()

        if not url.startswith(("http://", "https://")):
            raise ValueError("Formato de URL incorrecto")

        if forzar:
            etapa = "CACHE"
            descargar_inventario.clear(url)

        etapa = "DESCARGA / EXCEL"

        df = descargar_inventario(url)

        etapa = "COLUMNAS"

        inventario, duplicados = preparar_inventario(df)

        mensaje = (
            f"Inventario consultado correctamente: "
            f"{len(inventario):,} vehículos."
        )

        if duplicados:

            mensaje += (
                f" Se excluyeron {len(duplicados)} "
                f"series con información duplicada."
            )

        return inventario, mensaje, True

    except requests.exceptions.Timeout:

        diagnostico = (
            "TIMEOUT: La API no respondió dentro "
            "del tiempo de espera."
        )

    except requests.exceptions.HTTPError as error:

        codigo = (
            error.response.status_code
            if error.response is not None
            else "Desconocido"
        )

        diagnostico = (
            f"HTTP: El servidor respondió "
            f"con código {codigo}."
        )

    except requests.exceptions.ConnectionError:

        diagnostico = (
            "CONEXION: Streamlit no pudo establecer "
            "comunicación con el servidor del inventario."
        )

    except requests.exceptions.RequestException:

        diagnostico = (
            "SOLICITUD: Error durante la petición HTTP."
        )

    except Exception as error:

        diagnostico = (
            f"{etapa}: "
            f"{type(error).__name__}"
        )

    return (
        pd.DataFrame(columns=columnas),
        (
            "No fue posible consultar el inventario "
            "vehicular. Las refacciones siguen disponibles. "
            f"Diagnóstico: {diagnostico}"
        ),
        False
    )


# =====================================================
# 6. BUSCAR VEHICULO POR SERIE
# =====================================================

def buscar_vehiculo(serie, inventario):

    serie = normalizar_serie(serie)

    if not serie or inventario.empty:
        return None

    resultado = inventario[
        inventario["serie"] == serie
    ]

    if resultado.empty:
        return None

    return resultado.iloc[0].to_dict()


# =====================================================
# 7. COMPLEMENTAR BASE DE REFACCIONES
# =====================================================

def complementar_refacciones(refacciones, inventario):

    df = refacciones.copy()

    if "serie" not in df.columns:
        return df

    df["serie"] = df["serie"].apply(
        normalizar_serie
    )

    campos = [
        "placa",
        "marca",
        "linea",
        "modelo",
        "version",
        "tipo_vehiculo",
        "unidad_negocio",
        "sucursal"
    ]

    if inventario.empty:

        for campo in campos:

            df[f"{campo}_inventario"] = ""

        df["en_inventario"] = False

        return df

    datos = inventario.copy()

    datos = datos.rename(
        columns={
            campo: f"{campo}_inventario"
            for campo in campos
            if campo in datos.columns
        }
    )

    df = df.merge(
        datos,
        on="serie",
        how="left",
        validate="many_to_one",
        indicator="_cruce_inventario"
    )

    df["en_inventario"] = (
        df["_cruce_inventario"] == "both"
    )

    df = df.drop(
        columns=["_cruce_inventario"]
    )

    for campo in campos:

        columna = f"{campo}_inventario"

        if columna in df.columns:

            df[columna] = df[columna].fillna("")

        else:

            df[columna] = ""

    return df
