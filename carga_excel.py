
import streamlit as st
import pandas as pd
import re
import unicodedata
import math

from datetime import datetime, date, time, timedelta
from numbers import Real
from io import BytesIO

from conexion import (
    obtener_conexion,
    sesion_activa,
    puede_cargar_excel
)


# =====================================================
# REFACCIONES CASANOVA
# CARGA Y VALIDACION DE ARCHIVOS EXCEL
# =====================================================


# =====================================================
# 1. COLUMNAS ORIGINALES
# =====================================================

COLUMNAS = {
    "TALLER": "taller",
    "FOLIO_WS": "folio_ws",
    "SERIE": "serie",
    "PLACA": "placa",
    "TIPO_DE_VEHICULO": "tipo_vehiculo",
    "MARCA": "marca",
    "LINEA": "linea",
    "VERSION": "version",
    "MODELO": "modelo",
    "AREA": "area",
    "ACTIVIDAD": "actividad",
    "REFACCION": "refaccion",
    "CANTIDAD": "cantidad",
    "COMENTARIOS": "comentarios",
    "ESTATUS_REFACCION": "estatus_refaccion",
    "PERSONA_ALTA": "persona_alta",
    "FECHA_DE_ALTA": "fecha_alta",
    "HORA_ALTA": "hora_alta"
}

ALIAS = {
    "FECHA_ALTA": "FECHA_DE_ALTA",
    "HORA_DE_ALTA": "HORA_ALTA",
    "PLACAS": "PLACA",
    "TIPO_VEHICULO": "TIPO_DE_VEHICULO"
}


# =====================================================
# 2. NORMALIZAR ENCABEZADOS
# =====================================================

def normalizar_columna(valor):

    valor = str(valor).strip().upper()

    valor = unicodedata.normalize("NFKD", valor)

    valor = "".join(
        c for c in valor
        if not unicodedata.combining(c)
    )

    valor = re.sub(r"[^A-Z0-9]+", "_", valor)

    valor = valor.strip("_")

    return ALIAS.get(valor, valor)


# =====================================================
# 3. LIMPIAR VALORES
# =====================================================

def limpiar_texto(valor):

    if pd.isna(valor):
        return None

    if isinstance(valor, Real) and not isinstance(valor, bool):

        if math.isfinite(float(valor)) and float(valor).is_integer():
            return str(int(valor))

    valor = str(valor).strip()

    if not valor:
        return None

    return valor


def campo_obligatorio(valor):

    valor = limpiar_texto(valor)

    if valor is None:
        return None

    if valor.upper() in (
        "N/A", "NA", "NAN", "NONE", "NULL"
    ):
        return None

    return valor


def normalizar_ws(valor):

    valor = campo_obligatorio(valor)

    if valor is None:
        return None

    return re.sub(r"\s+", "", valor).upper()


def normalizar_serie(valor):

    valor = campo_obligatorio(valor)

    if valor is None:
        return None

    return re.sub(r"\s+", "", valor).upper()


# =====================================================
# 4. CONVERTIR FECHA DE ALTA
# =====================================================

def convertir_fecha(valor):

    if pd.isna(valor):
        return None

    try:

        if isinstance(valor, datetime):
            return valor.date().isoformat()

        if isinstance(valor, date):
            return valor.isoformat()

        if isinstance(valor, Real):

            fecha = pd.to_datetime(
                valor,
                unit="D",
                origin="1899-12-30"
            )

        else:

            texto = str(valor).strip()

            if re.match(r"^\d{4}-\d{2}-\d{2}", texto):

                fecha = pd.to_datetime(
                    texto,
                    errors="raise"
                )

            else:

                fecha = pd.to_datetime(
                    texto,
                    dayfirst=True,
                    errors="raise"
                )

        return fecha.date().isoformat()

    except Exception:

        return None


# =====================================================
# 5. CONVERTIR HORA DE ALTA
# =====================================================

def convertir_hora(valor):

    if pd.isna(valor):
        return None

    try:

        if isinstance(valor, datetime):

            hora = valor.time()

        elif isinstance(valor, time):

            hora = valor

        elif isinstance(valor, (timedelta, pd.Timedelta)):

            segundos = valor.total_seconds()

            if not 0 <= segundos < 86400:
                return None

            hora = (
                datetime(2000, 1, 1)
                + timedelta(seconds=segundos)
            ).time()

        elif isinstance(valor, Real):

            if not 0 <= float(valor) < 1:
                return None

            microsegundos = round(
                float(valor) * 86400 * 1000000
            )

            if microsegundos >= 86400000000:
                return None

            hora = (
                datetime(2000, 1, 1)
                + timedelta(microseconds=microsegundos)
            ).time()

        else:

            texto = str(valor).strip()

            try:

                hora = time.fromisoformat(texto)

            except ValueError:

                hora = None

                formatos = [
                    "%H:%M:%S.%f",
                    "%H:%M:%S",
                    "%H:%M",
                    "%I:%M:%S %p",
                    "%I:%M %p"
                ]

                for formato in formatos:

                    try:

                        hora = datetime.strptime(
                            texto,
                            formato
                        ).time()

                        break

                    except ValueError:
                        continue

                if hora is None:
                    return None

        if hora.tzinfo is not None:
            return None

        return hora.isoformat(
            timespec="microseconds"
        )

    except Exception:

        return None


# =====================================================
# 6. OBTENER CODIGO DE REFACCION
# =====================================================

def obtener_codigo_refaccion(valor):

    valor = campo_obligatorio(valor)

    if valor is None:
        return None

    if " - " not in valor:
        return None

    codigo = valor.split(" - ", 1)[0]

    codigo = codigo.strip().upper()

    return campo_obligatorio(codigo)


# =====================================================
# 7. GENERAR IDENTIFICADOR UNICO
# =====================================================

def generar_identificador(
    folio_ws,
    codigo,
    fecha,
    hora,
    comentarios=None
):

    if not all([
        folio_ws,
        codigo,
        fecha,
        hora
    ]):
        return None

    fecha_id = datetime.strptime(
        fecha,
        "%Y-%m-%d"
    ).strftime("%Y%m%d")

    hora_id = time.fromisoformat(
        hora
    ).strftime("%H%M%S.%f")

    comentario_normalizado = re.sub(
        r"\s+", " ", comentarios or ""
    ).strip().upper()

    return (
        f"{folio_ws}|"
        f"{codigo}|"
        f"{fecha_id}|"
        f"{hora_id}|"
        f"{comentario_normalizado}"
    )


# =====================================================
# 8. LEER ARCHIVO EXCEL
# =====================================================

def leer_excel(archivo):

    if hasattr(archivo, "getvalue"):
        contenido = archivo.getvalue()
    else:
        contenido = archivo.read()

    df = pd.read_excel(
        BytesIO(contenido),
        engine="openpyxl",
        dtype=object
    )

    if len(df.columns) < 18:

        raise ValueError(
            "El archivo contiene menos de "
            "las 18 columnas requeridas."
        )

    # Utilizar únicamente las primeras 18 columnas.

    df = df.iloc[:, :18].copy()

    df.columns = [
        normalizar_columna(c)
        for c in df.columns
    ]

    if df.columns.duplicated().any():

        raise ValueError(
            "El Excel contiene encabezados duplicados."
        )

    faltantes = [
        c for c in COLUMNAS
        if c not in df.columns
    ]

    if faltantes:

        raise ValueError(
            "Faltan columnas obligatorias: "
            + ", ".join(faltantes)
        )

    df = df.rename(columns=COLUMNAS)

    # Conservar el número original de fila del Excel.
    # Se considera que la fila 1 contiene encabezados.

    df["fila_excel"] = df.index + 2

    df = df.dropna(
        how="all",
        subset=list(COLUMNAS.values())
    )

    if df.empty:

        raise ValueError(
            "El archivo no contiene registros."
        )

    df = df[df["taller"].map(lambda v: (limpiar_texto(v) or "").upper() == "CENTENARIO")].copy()
    if df.empty:
        raise ValueError("El archivo no contiene registros de Centenario. No se aplicaron cambios.")
    df["taller"] = "CENTENARIO"
    return df


# =====================================================
# 9. VALIDAR Y PREPARAR REGISTROS
# =====================================================

def preparar_registros(df):

    registros = []
    errores = []
    referencias = []

    for _, fila in df.iterrows():

        numero_fila = int(fila["fila_excel"])

        registro = {}

        for campo in COLUMNAS.values():

            registro[campo] = limpiar_texto(
                fila[campo]
            )

        registro["folio_ws"] = normalizar_ws(
            fila["folio_ws"]
        )

        registro["serie"] = normalizar_serie(
            fila["serie"]
        )

        registro["fecha_alta"] = convertir_fecha(
            fila["fecha_alta"]
        )

        registro["hora_alta"] = convertir_hora(
            fila["hora_alta"]
        )

        codigo = obtener_codigo_refaccion(
            fila["refaccion"]
        )

        motivos = []

        if not registro["folio_ws"]:
            motivos.append("Folio WS vacío")

        if not registro["serie"]:
            motivos.append("Serie vacía")

        if not codigo:
            motivos.append(
                "Código de refacción inválido"
            )

        if not registro["fecha_alta"]:
            motivos.append(
                "Fecha de alta inválida o vacía"
            )

        if not registro["hora_alta"]:
            motivos.append(
                "Hora de alta inválida o vacía"
            )

        try:

            cantidad = float(fila["cantidad"])

            if not math.isfinite(cantidad):
                raise ValueError()

            registro["cantidad"] = cantidad

        except Exception:

            registro["cantidad"] = None

            motivos.append(
                "Cantidad inválida o vacía"
            )

        identificador = generar_identificador(
            registro["folio_ws"],
            codigo,
            registro["fecha_alta"],
            registro["hora_alta"],
            registro["comentarios"]
        )

        referencia = {

            "Fila Excel": numero_fila,
            "Folio WS": registro["folio_ws"],
            "Serie": registro["serie"],
            "Código": codigo,
            "Refacción": registro["refaccion"],
            "Comentarios": registro["comentarios"],
            "Fecha de alta": registro["fecha_alta"],
            "Hora alta": registro["hora_alta"],
            "Identificador": identificador

        }

        referencias.append(referencia)

        if motivos:

            errores.append({
                **referencia,
                "Motivo": "; ".join(motivos)
            })

        else:

            registros.append(registro)

    referencias = pd.DataFrame(referencias)

    # =================================================
    # 10. DETECTAR IDENTIFICADORES DUPLICADOS
    # =================================================

    duplicados = referencias[
        referencias["Identificador"].notna()
        & referencias["Identificador"].duplicated(
            keep=False
        )
    ].copy()

    for _, fila in duplicados.iterrows():

        error = fila.to_dict()

        error["Motivo"] = (
            "Identificador duplicado"
        )

        errores.append(error)

    # =================================================
    # 11. VALIDAR WS ASOCIADAS A DIFERENTES SERIES
    # =================================================

    series_por_ws = (
        referencias
        .dropna(subset=["Folio WS", "Serie"])
        .groupby("Folio WS")["Serie"]
        .nunique()
    )

    ws_incorrectas = series_por_ws[
        series_por_ws > 1
    ].index.tolist()

    inconsistencias = referencias[
        referencias["Folio WS"].isin(
            ws_incorrectas
        )
    ]

    for _, fila in inconsistencias.iterrows():

        error = fila.to_dict()

        error["Motivo"] = (
            "La misma WS está asociada "
            "a diferentes series"
        )

        errores.append(error)

    df_errores = pd.DataFrame(errores)

    if not df_errores.empty:

        df_errores = (
            df_errores
            .drop_duplicates()
            .sort_values("Fila Excel")
            .reset_index(drop=True)
        )

        return [], df_errores

    return registros, df_errores


# =====================================================
# 12. ENVIAR REGISTROS A SUPABASE
# =====================================================

def ejecutar_carga(registros, nombre_archivo):

    if not sesion_activa():
        raise PermissionError(
            "Tu sesión no está activa."
        )

    if not puede_cargar_excel():

        raise PermissionError(
            "No tienes permisos para cargar archivos."
        )

    if not registros:

        raise ValueError(
            "No existen registros válidos para cargar."
        )

    cliente = obtener_conexion()

    respuesta = cliente.rpc(

        "cargar_refacciones",

        {
            "p_registros": registros,
            "p_nombre_archivo": nombre_archivo
        }

    ).execute()

    return respuesta.data


# =====================================================
# 13. MOSTRAR RESULTADOS DE LA CARGA
# =====================================================

def mostrar_resultados(resultado):

    st.success(
        "Base de refacciones actualizada correctamente."
    )

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "Registros del Excel",
        resultado.get("total_registros", 0)
    )

    col2.metric(
        "Refacciones nuevas",
        resultado.get("registros_nuevos", 0)
    )

    col3.metric(
        "Estatus conservados",
        resultado.get("estatus_conservados", 0)
    )

    col4, col5, col6 = st.columns(3)

    col4.metric(
        "Fuera de base",
        resultado.get("registros_fuera_base", 0)
    )

    col5.metric(
        "Reactivadas",
        resultado.get("registros_reactivados", 0)
    )

    col6.metric(
        "Duplicados",
        resultado.get("duplicados_detectados", 0)
    )

    st.caption(
        "Archivo: "
        + str(resultado.get("archivo", ""))
    )

    st.info(
        "Los estatus, comentarios de seguimiento "
        "y fechas estimadas de entrega existentes "
        "se han conservado."
    )


# =====================================================
# 14. MODULO DE CARGA EN STREAMLIT
# =====================================================

def mostrar_modulo_carga():

    st.subheader(
        "Actualizar base de refacciones"
    )

    if not sesion_activa() or not puede_cargar_excel():

        st.error(
            "No tienes permisos para cargar archivos."
        )

        return

    st.caption(
        "Selecciona el concentrado completo de "
        "refacciones pendientes. Solo se importará Taller Centenario."
    )

    archivo = st.file_uploader(

        "Archivo de refacciones pendientes",

        type=["xlsx", "xlsm"],

        accept_multiple_files=False,

        key="archivo_refacciones"

    )

    if archivo is None:
        return

    try:

        df = leer_excel(archivo)

        registros, errores = preparar_registros(df)

    except Exception as error:

        st.error(
            f"No fue posible procesar el Excel: {error}"
        )

        st.info(
            "La base de refacciones no ha sido modificada."
        )

        return

    # Mostrar las filas exactas con inconsistencias.

    if not errores.empty:

        st.error(
            "Carga rechazada. Se encontraron "
            "inconsistencias en el archivo."
        )

        st.dataframe(

            errores.drop(
                columns=["Identificador"],
                errors="ignore"
            ),

            use_container_width=True,

            hide_index=True

        )

        st.warning(
            "Corrige las filas indicadas en el Excel "
            "y vuelve a seleccionar el archivo."
        )

        st.info(
            "La base de refacciones no ha sido modificada."
        )

        return

    st.success(
        f"Archivo validado: {len(registros):,} "
        "registros sin inconsistencias locales."
    )

    st.caption(
        "La actualización conservará el seguimiento "
        "de las refacciones existentes. Los registros "
        "ausentes pasarán a fuera de base."
    )

    if st.button(

        "Actualizar base de refacciones",

        type="primary",

        use_container_width=True,

        key="ejecutar_carga_refacciones"

    ):

        try:

            with st.spinner(
                "Actualizando base de refacciones..."
            ):

                resultado = ejecutar_carga(
                    registros,
                    archivo.name
                )

            if (
                isinstance(resultado, dict)
                and resultado.get("resultado") == "EXITOSA"
            ):

                mostrar_resultados(resultado)

            else:

                st.warning(
                    "No se pudo confirmar el resultado. "
                    "Consulta el historial de cargas "
                    "antes de volver a intentarlo."
                )

        except Exception:

            st.error(
                "No fue posible confirmar la actualización. "
                "Consulta el historial de cargas antes "
                "de volver a intentarlo."
            )
