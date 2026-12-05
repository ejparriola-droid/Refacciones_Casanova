
import streamlit as st
import logging
from supabase import create_client
from supabase.lib.client_options import ClientOptions


# =====================================================
# REFACCIONES CASANOVA
# CONEXION Y AUTENTICACION
# VERSION CON DIAGNOSTICO
# =====================================================

logger = logging.getLogger("refacciones.conexion")
logger.setLevel(logging.INFO)


def registrar_error(etapa, error):

    tipo = type(error).__name__
    if isinstance(error, AttributeError):
        atributo = getattr(error, "name", None)
        objeto = getattr(error, "obj", None)

        logger.error(
            "[DIAGNOSTICO] Atributo faltante: %s | Objeto: %s",
            atributo if atributo and atributo.isidentifier()
            else "No identificado",
            type(objeto).__name__
        )
    codigo = getattr(error, "code", None)

    # Solo registrar codigos conocidos y seguros.
    codigos_seguros = {
        "invalid_credentials",
        "email_not_confirmed",
        "user_not_found",
        "user_banned",
        "over_request_rate_limit",
        "unexpected_failure",
        "42501",
        "42P17",
        "PGRST301",
        "PGRST302"
    }

    if isinstance(codigo, str) and codigo in codigos_seguros:
        codigo_seguro = codigo
    else:
        codigo_seguro = "No identificado"

    estado = getattr(error, "status", None)

    if not isinstance(estado, int):
        estado = getattr(error, "status_code", None)

    if not isinstance(estado, int):
        estado = "No disponible"

    logger.error(
        "[DIAGNOSTICO] Etapa: %s | Tipo: %s | "
        "Codigo: %s | HTTP: %s",
        etapa,
        tipo,
        codigo_seguro,
        estado
    )


# =====================================================
# 1. CONEXION CON SUPABASE
# =====================================================

def crear_conexion():

    logger.info(
        "[DIAGNOSTICO] Verificando Secrets de Streamlit"
    )

    url = st.secrets["SUPABASE_URL"]
    key = st.secrets["SUPABASE_KEY"]

    if not isinstance(url, str) or not url.strip():
        raise ValueError("SUPABASE_URL no configurada")

    if not isinstance(key, str) or not key.strip():
        raise ValueError("SUPABASE_KEY no configurada")

    url = url.strip()
    key = key.strip()

    if not url.startswith("https://"):
        raise ValueError("Formato de URL incorrecto")

    logger.info(
        "[DIAGNOSTICO] Secrets encontrados"
    )

    if key.startswith("sb_publishable_"):
        logger.info(
            "[DIAGNOSTICO] Tipo de clave: Publishable"
        )

    elif key.startswith("eyJ"):
        logger.info(
            "[DIAGNOSTICO] Tipo de clave: JWT Legacy"
        )

    else:
        logger.warning(
            "[DIAGNOSTICO] Formato de clave no reconocido"
        )

    cliente = create_client(
        url,
        key,
        options=ClientOptions(
            auto_refresh_token=True,
            persist_session=False
        )
    )

    logger.info(
        "[DIAGNOSTICO] Cliente Supabase creado"
    )

    return cliente


def obtener_conexion():

    if "supabase" not in st.session_state:

        st.session_state["supabase"] = crear_conexion()

    return st.session_state["supabase"]


# =====================================================
# 2. INICIALIZAR SESION
# =====================================================

def inicializar_sesion():

    valores = {
        "autenticado": False,
        "usuario_id": None,
        "nombre_usuario": None,
        "nombre": None,
        "correo": None,
        "area": None,
        "rol": None
    }

    for clave, valor in valores.items():

        if clave not in st.session_state:

            st.session_state[clave] = valor


# =====================================================
# 3. INICIO DE SESION
# =====================================================

def iniciar_sesion(nombre_usuario, password):

    inicializar_sesion()

    nombre_usuario = nombre_usuario.strip().lower()

    if not nombre_usuario or not password:

        return False, "Ingresa tu usuario y contraseña."

    correo = f"{nombre_usuario}@refacciones.example"

    cliente = None
    etapa = "Creacion de conexion"

    logger.info(
        "[DIAGNOSTICO] Iniciando proceso de autenticacion"
    )

    try:

        cliente = crear_conexion()

        etapa = "Autenticacion Supabase Auth"

        logger.info(
            "[DIAGNOSTICO] Enviando solicitud de autenticacion"
        )

        respuesta = cliente.auth.sign_in_with_password({
            "email": correo,
            "password": password
        })

        if not respuesta.user:

            logger.warning(
                "[DIAGNOSTICO] Auth no devolvio usuario"
            )

            return False, "Usuario o contraseña incorrectos."

        logger.info(
            "[DIAGNOSTICO] Autenticacion correcta"
        )

        usuario_id = respuesta.user.id

        etapa = "Consulta de perfil en tabla usuarios"

        logger.info(
            "[DIAGNOSTICO] Consultando perfil del usuario"
        )

        resultado = (
            cliente.table("usuarios")
            .select(
                "id,nombre,nombre_usuario,"
                "correo,area,rol,activo"
            )
            .eq("id", usuario_id)
            .eq("activo", True)
            .limit(1)
            .execute()
        )

        if not resultado.data:

            logger.warning(
                "[DIAGNOSTICO] Perfil no encontrado "
                "o acceso restringido por RLS"
            )

            cliente.auth.sign_out()

            return False, (
                "Usuario inactivo o sin permisos "
                "para acceder al sistema."
            )

        perfil = resultado.data[0]

        etapa = "Registro de sesion en Streamlit"

        st.session_state["supabase"] = cliente
        st.session_state["usuario_id"] = perfil["id"]
        st.session_state["nombre_usuario"] = perfil["nombre_usuario"]
        st.session_state["nombre"] = perfil["nombre"]
        st.session_state["correo"] = perfil["correo"]
        st.session_state["area"] = perfil["area"]
        st.session_state["rol"] = perfil["rol"]
        st.session_state["autenticado"] = True

        logger.info(
            "[DIAGNOSTICO] Inicio de sesion completado"
        )

        return True, "Inicio de sesión correcto."

    except Exception as error:

        registrar_error(etapa, error)

        if cliente is not None:

            try:
                cliente.auth.sign_out()
            except Exception:
                pass

        return False, (
            "No fue posible iniciar sesión. "
            "Verifica tus credenciales o conexión."
        )


# =====================================================
# 4. VALIDAR SESION
# =====================================================

def sesion_activa():

    if not st.session_state.get("autenticado", False):

        return False

    etapa = "Validacion de sesion"

    try:

        cliente = obtener_conexion()

        etapa = "Validacion de usuario autenticado"

        respuesta = cliente.auth.get_user()

        if not respuesta.user:

            cerrar_sesion()
            return False

        if respuesta.user.id != st.session_state.get("usuario_id"):

            cerrar_sesion()
            return False

        etapa = "Validacion de perfil activo"

        resultado = (
            cliente.table("usuarios")
            .select("id,nombre,nombre_usuario,correo,area,rol,activo")
            .eq("id", respuesta.user.id)
            .eq("activo", True)
            .limit(1)
            .execute()
        )

        if not resultado.data:

            cerrar_sesion()
            return False

        perfil = resultado.data[0]

        for campo in (
            "nombre", "nombre_usuario",
            "correo", "area", "rol"
        ):
            st.session_state[campo] = perfil[campo]

        return True

    except Exception as error:

        registrar_error(etapa, error)

        return False


# =====================================================
# 5. VALIDAR PERMISOS
# =====================================================

def es_admin():

    return (
        st.session_state.get("autenticado", False)
        and st.session_state.get("rol") == "ADMIN"
    )


def puede_modificar_fecha_entrega():

    return (
        st.session_state.get("autenticado", False)
        and (
            es_admin()
            or st.session_state.get("area") == "ADQUISICIONES"
        )
    )


def puede_cargar_excel():

    return st.session_state.get("autenticado", False)


def puede_modificar_seguimiento():

    return st.session_state.get("autenticado", False)


def puede_restablecer_password():

    return es_admin()


# =====================================================
# 6. OBTENER DATOS DEL USUARIO
# =====================================================

def obtener_usuario():

    return {
        "id": st.session_state.get("usuario_id"),
        "nombre": st.session_state.get("nombre"),
        "nombre_usuario": st.session_state.get("nombre_usuario"),
        "correo": st.session_state.get("correo"),
        "area": st.session_state.get("area"),
        "rol": st.session_state.get("rol")
    }


# =====================================================
# 7. CERRAR SESION
# =====================================================

def cerrar_sesion():

    try:

        cliente = st.session_state.get("supabase")

        if cliente is not None:

            cliente.auth.sign_out()

    except Exception:

        pass

    finally:

        for clave in list(st.session_state.keys()):

            del st.session_state[clave]

        inicializar_sesion()
