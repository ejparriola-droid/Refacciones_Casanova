
import streamlit as st

from supabase import create_client
from supabase.lib.client_options import ClientOptions

from conexion import (
    sesion_activa,
    es_admin,
    obtener_usuario
)


# =====================================================
# REFACCIONES CASANOVA
# RESTABLECIMIENTO DE CONTRASEÑAS
# =====================================================


# =====================================================
# 1. VALIDAR ADMINISTRADOR
# =====================================================

def validar_administrador():

    if not sesion_activa():

        raise PermissionError(
            "Tu sesión no está activa."
        )

    if not es_admin():

        raise PermissionError(
            "Esta función es exclusiva del administrador."
        )

    return True


# =====================================================
# 2. CONEXION ADMINISTRATIVA
# =====================================================

def obtener_conexion_admin():

    validar_administrador()

    return create_client(

        st.secrets["SUPABASE_URL"],

        st.secrets["SUPABASE_SERVICE_ROLE_KEY"],

        options=ClientOptions(
            auto_refresh_token=False,
            persist_session=False
        )

    )


# =====================================================
# 3. CONSULTAR USUARIOS
# =====================================================

def consultar_usuarios():

    cliente = obtener_conexion_admin()

    respuesta = (

        cliente.table("usuarios")

        .select(
            "id,nombre,nombre_usuario,"
            "area,rol,activo"
        )

        .eq("activo", True)

        .order("nombre")

        .execute()

    )

    return respuesta.data or []


# =====================================================
# 4. VALIDAR CONTRASEÑA
# =====================================================

def validar_password(password, confirmacion):

    if not password:

        return False, "Ingresa una contraseña."

    if len(password) < 10:

        return False, (
            "La contraseña debe contener "
            "al menos 10 caracteres."
        )

    if not any(c.isupper() for c in password):

        return False, (
            "Incluye al menos una letra mayúscula."
        )

    if not any(c.islower() for c in password):

        return False, (
            "Incluye al menos una letra minúscula."
        )

    if not any(c.isdigit() for c in password):

        return False, (
            "Incluye al menos un número."
        )

    if password != confirmacion:

        return False, (
            "Las contraseñas no coinciden."
        )

    return True, "Contraseña válida."


# =====================================================
# 5. RESTABLECER CONTRASEÑA
# =====================================================

def restablecer_password(
    usuario_id,
    password,
    confirmacion
):

    validar_administrador()

    valido, mensaje = validar_password(
        password,
        confirmacion
    )

    if not valido:

        return False, mensaje

    try:

        cliente = obtener_conexion_admin()

        resultado = (

            cliente.table("usuarios")

            .select("id,nombre,nombre_usuario,activo")

            .eq("id", usuario_id)

            .eq("activo", True)

            .limit(1)

            .execute()

        )

        if not resultado.data:

            return False, (
                "El usuario no existe o está inactivo."
            )

        usuario = resultado.data[0]

        respuesta = cliente.auth.admin.update_user_by_id(

            usuario_id,

            {
                "password": password
            }

        )

        if not respuesta.user:

            return False, (
                "No se pudo confirmar el cambio."
            )

        return True, (
            "Contraseña actualizada correctamente para "
            + usuario["nombre_usuario"]
        )

    except Exception:

        return False, (
            "No fue posible actualizar la contraseña. "
            "Verifica la configuración administrativa."
        )


# =====================================================
# 6. MOSTRAR MODULO DE CONTRASEÑAS
# =====================================================

def mostrar_modulo_usuarios():

    if not sesion_activa() or not es_admin():

        st.error(
            "No tienes permisos para acceder a esta sección."
        )

        return

    st.subheader("Restablecer contraseña")

    st.caption(
        "Función exclusiva del administrador."
    )

    try:

        usuarios = consultar_usuarios()

    except Exception:

        st.error(
            "No fue posible consultar los usuarios."
        )

        return

    if not usuarios:

        st.info(
            "No existen usuarios activos."
        )

        return

    opciones = {

        usuario["id"]: usuario

        for usuario in usuarios

    }

    with st.form(
        "form_restablecer_password",
        clear_on_submit=True
    ):

        usuario_id = st.selectbox(

            "Seleccionar usuario",

            options=list(opciones.keys()),

            format_func=lambda uid: (
                f"{opciones[uid]['nombre']} "
                f"({opciones[uid]['nombre_usuario']})"
            ),

            index=None,

            placeholder="Selecciona un usuario"

        )

        password = st.text_input(

            "Nueva contraseña",

            type="password"

        )

        confirmacion = st.text_input(

            "Confirmar contraseña",

            type="password"

        )

        st.caption(
            "Mínimo 10 caracteres, una mayúscula, "
            "una minúscula y un número."
        )

        confirmar = st.checkbox(

            "Confirmo el restablecimiento de contraseña."

        )

        guardar = st.form_submit_button(

            "Restablecer contraseña",

            type="primary",

            use_container_width=True

        )

    if guardar:

        if usuario_id is None:

            st.warning(
                "Selecciona un usuario."
            )

            return

        if not confirmar:

            st.warning(
                "Debes confirmar el cambio."
            )

            return

        with st.spinner(
            "Actualizando contraseña..."
        ):

            correcto, mensaje = restablecer_password(

                usuario_id,

                password,

                confirmacion

            )

        if correcto:

            st.success(mensaje)

            usuario_actual = obtener_usuario()

            if usuario_id == usuario_actual["id"]:

                st.info(
                    "Has actualizado tu propia contraseña. "
                    "Utilízala en tu próximo inicio de sesión."
                )

        else:

            st.error(mensaje)
