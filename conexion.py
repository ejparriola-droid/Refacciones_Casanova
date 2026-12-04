
import streamlit as st
from supabase import create_client
from supabase.lib.client_options import ClientOptions


# =====================================================
# REFACCIONES CASANOVA
# CONEXION Y AUTENTICACION
# =====================================================


# =====================================================
# 1. CONEXION CON SUPABASE
# =====================================================

def crear_conexion():

    return create_client(
        st.secrets["SUPABASE_URL"],
        st.secrets["SUPABASE_KEY"],
        options=ClientOptions(
            auto_refresh_token=True,
            persist_session=False
        )
    )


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

    try:

        cliente = crear_conexion()

        respuesta = cliente.auth.sign_in_with_password({
            "email": correo,
            "password": password
        })

        if not respuesta.user:

            return False, "Usuario o contraseña incorrectos."

        usuario_id = respuesta.user.id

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

            cliente.auth.sign_out()

            return False, (
                "Usuario inactivo o sin permisos "
                "para acceder al sistema."
            )

        perfil = resultado.data[0]

        st.session_state["supabase"] = cliente
        st.session_state["usuario_id"] = perfil["id"]
        st.session_state["nombre_usuario"] = perfil["nombre_usuario"]
        st.session_state["nombre"] = perfil["nombre"]
        st.session_state["correo"] = perfil["correo"]
        st.session_state["area"] = perfil["area"]
        st.session_state["rol"] = perfil["rol"]
        st.session_state["autenticado"] = True

        return True, "Inicio de sesión correcto."

    except Exception:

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

    try:

        cliente = obtener_conexion()

        respuesta = cliente.auth.get_user()

        if not respuesta.user:

            cerrar_sesion()
            return False

        if respuesta.user.id != st.session_state.get("usuario_id"):

            cerrar_sesion()
            return False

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

    except Exception:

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
