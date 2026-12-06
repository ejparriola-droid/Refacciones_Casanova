
import re
import streamlit as st

from supabase import create_client
from supabase import ClientOptions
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

    for clave in ("SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY"):
        if clave not in st.secrets or not str(st.secrets[clave]).strip():
            raise KeyError(clave)
    return create_client(

        st.secrets["SUPABASE_URL"].strip(),

        st.secrets["SUPABASE_SERVICE_ROLE_KEY"].strip(),

        options=ClientOptions(
            auto_refresh_token=False,
            persist_session=False
        )

    )


# =====================================================
# 3. CONSULTAR USUARIOS
# =====================================================

def consultar_usuarios(solo_activos=True):

    cliente = obtener_conexion_admin()

    consulta = cliente.table("usuarios").select("id,nombre,nombre_usuario,area,rol,activo")
    if solo_activos:
        consulta = consulta.eq("activo", True)
    return consulta.order("nombre").execute().data or []


# =====================================================
# 4. VALIDAR CONTRASEÑA
# =====================================================

def validar_password(password, confirmacion):

    if not password:

        return False, "Ingresa una contraseña."

    if len(password) < 8:

        return False, (
            "La contraseña debe contener "
            "al menos 8 caracteres."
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

PERFILES = {
    'Taller': ('TALLER', 'USUARIO'),
    'Almacén': ('ALMACÉN', 'USUARIO'),
    'Adquisiciones': ('ADQUISICIONES', 'USUARIO'),
    'Administrador': ('ADMINISTRACIÓN', 'ADMIN'),
}


def crear_usuario(nombre, login, perfil, password, confirmacion, activo=True):
    cliente = obtener_conexion_admin()
    nombre, login = nombre.strip(), login.strip().lower()
    if not nombre or not re.fullmatch(r'[a-z0-9][a-z0-9._-]{2,63}', login):
        return False, 'Ingresa un nombre y un usuario válido de 3 a 64 caracteres, sin espacios.'
    valido, mensaje = validar_password(password, confirmacion)
    if not valido:
        return False, mensaje
    if perfil not in PERFILES:
        return False, 'Perfil inválido.'
    area, rol = PERFILES[perfil]
    correo = f'{login}@refacciones.example'
    try:
        existente = cliente.table('usuarios').select('id').eq('nombre_usuario', login).limit(1).execute()
        if existente.data:
            return False, 'El nombre de usuario ya existe.'
        respuesta = cliente.auth.admin.create_user({'email': correo, 'password': password, 'email_confirm': True})
        if not respuesta.user:
            return False, 'No se confirmó la creación en Auth.'
        uid = str(respuesta.user.id)
    except Exception:
        return False, 'No se pudo crear la cuenta en Auth. Verifica si el usuario ya existe.'
    try:
        cliente.table('usuarios').insert({'id': uid, 'nombre': nombre, 'nombre_usuario': login, 'correo': correo, 'area': area, 'rol': rol, 'activo': bool(activo)}).execute()
        return True, f'Usuario {login} creado correctamente.'
    except Exception:
        # No borrar una cuenta si el perfil pudo haberse guardado pese a un error de red.
        try:
            resultado = cliente.table('usuarios').select('id').eq('id', uid).execute()
            if resultado.data:
                return True, f'Usuario {login} creado correctamente.'
            cliente.auth.admin.delete_user(uid)
        except Exception:
            return False, 'Alta incompleta o no confirmada. Revisa Auth y el perfil en Supabase antes de reintentar.'
        return False, 'No se pudo guardar el perfil. Se revirtió el alta en Auth.'


def editar_usuario(uid, nombre, perfil, activo):
    cliente = obtener_conexion_admin()
    nombre = nombre.strip()
    if not nombre or perfil not in PERFILES:
        return False, 'Nombre o perfil inválido.'
    area, rol = PERFILES[perfil]
    if str(uid) == str(obtener_usuario()['id']) and (not activo or rol != 'ADMIN'):
        return False, 'No puedes desactivar tu cuenta ni quitarte permisos de administrador.'
    try:
        respuesta = cliente.table('usuarios').update({'nombre': nombre, 'area': area, 'rol': rol, 'activo': bool(activo)}).eq('id', uid).execute()
        if not respuesta.data:
            return False, 'No se confirmó la actualización del perfil.'
        return True, 'Perfil actualizado correctamente.'
    except Exception:
        return False, 'No fue posible actualizar el perfil.'


def mostrar_modulo_usuarios():
    validar_administrador()
    st.subheader('Administración de usuarios')
    st.caption('Función exclusiva del administrador.')
    if 'mensaje_admin_usuarios' in st.session_state:
        st.success(st.session_state.pop('mensaje_admin_usuarios'))
    try:
        usuarios = consultar_usuarios(False)
    except Exception as error:
        tipo = type(error).__name__
        codigo = getattr(error, "code", None)
        estado = getattr(error, "status", None) or getattr(error, "status_code", None)
        if isinstance(error, KeyError) and error.args and error.args[0] in ("SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY"):
            st.error(f"Falta configurar el Secret: {error.args[0]}")
        else:
            st.error("No fue posible consultar los usuarios.")
        st.caption(f"Diagnóstico: {tipo} | Código: {codigo if isinstance(codigo, str) and re.fullmatch(r'[A-Za-z0-9_]{1,60}', codigo) else 'No disponible'} | HTTP: {estado if isinstance(estado, int) else 'No disponible'}")
        return
    crear, gestionar, claves = st.tabs(['Crear usuario', 'Gestionar usuarios', 'Contraseñas'])
    with crear:
        with st.form('alta_usuario', clear_on_submit=True):
            nombre = st.text_input('Nombre completo')
            login = st.text_input('Nombre de usuario', placeholder='juan.perez')
            perfil = st.selectbox('Perfil', list(PERFILES))
            password = st.text_input('Contraseña inicial', type='password')
            confirmacion = st.text_input('Confirmar contraseña', type='password')
            activo = st.checkbox('Usuario activo', value=True)
            enviar = st.form_submit_button('Crear usuario', type='primary')
        if enviar:
            ok, msg = crear_usuario(nombre, login, perfil, password, confirmacion, activo)
            if ok:
                st.session_state['mensaje_admin_usuarios'] = msg
                st.rerun()
            st.error(msg)
    with gestionar:
        buscar = st.text_input('Buscar por nombre o usuario').strip().casefold()
        filtro = st.selectbox('Perfil a consultar', ['Todos'] + list(PERFILES))
        visibles = [u for u in usuarios if (not buscar or buscar in (u['nombre']+' '+u['nombre_usuario']).casefold()) and (filtro == 'Todos' or (u['area'],u['rol']) == PERFILES[filtro])]
        st.dataframe([{'Nombre': u['nombre'], 'Usuario': u['nombre_usuario'], 'Área': u['area'], 'Rol': u['rol'], 'Estado': 'Activo' if u['activo'] else 'Inactivo'} for u in visibles], hide_index=True, use_container_width=True)
        opciones = {u['id']:u for u in visibles}
        uid = st.selectbox('Usuario a editar', list(opciones), format_func=lambda i: opciones[i]['nombre_usuario'], index=None)
        if uid is not None:
            u = opciones[uid]
            propio = str(uid) == str(obtener_usuario()['id'])
            actual = next((k for k,v in PERFILES.items() if v == (u['area'],u['rol'])), None)
            if actual is None:
                st.warning('El perfil actual no coincide con los cuatro perfiles previstos. Revisa antes de guardar.')
            with st.form(f'editar_{uid}'):
                nombre = st.text_input('Nombre completo', value=u['nombre'])
                perfil = st.selectbox('Perfil', list(PERFILES), index=list(PERFILES).index(actual) if actual else None, disabled=propio)
                activo = st.checkbox('Usuario activo', value=u['activo'], disabled=propio)
                confirmar = st.checkbox('Confirmo los cambios del perfil')
                guardar = st.form_submit_button('Guardar cambios', type='primary')
            if guardar:
                if not confirmar:
                    st.warning('Confirma los cambios.')
                else:
                    ok,msg = editar_usuario(uid,nombre,perfil,activo)
                    if ok:
                        st.session_state['mensaje_admin_usuarios'] = msg
                        st.rerun()
                    st.error(msg)
    with claves:
        opciones = {u['id']:u for u in usuarios if u['activo']}
        with st.form('form_restablecer_password', clear_on_submit=True):
            uid = st.selectbox('Seleccionar usuario', list(opciones), format_func=lambda i: opciones[i]['nombre_usuario'], index=None)
            password = st.text_input('Nueva contraseña', type='password')
            confirmacion = st.text_input('Confirmar contraseña', type='password')
            st.caption('Mínimo 8 caracteres.')
            confirmar = st.checkbox('Confirmo el restablecimiento de contraseña.')
            guardar = st.form_submit_button('Restablecer contraseña', type='primary')
        if guardar:
            if uid is None or not confirmar:
                st.warning('Selecciona un usuario y confirma el cambio.')
            else:
                ok,msg = restablecer_password(uid,password,confirmacion)
                if ok:
                    st.success(msg)
                else:
                    st.error(msg)
