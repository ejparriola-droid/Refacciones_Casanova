import re
from html import escape
from io import BytesIO
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from conexion import (inicializar_sesion, iniciar_sesion, sesion_activa,
                      obtener_conexion, obtener_usuario, cerrar_sesion,
                      es_admin, puede_modificar_fecha_entrega, crear_conexion, registrar_error)
from inventario import obtener_inventario, buscar_vehiculo, normalizar_serie
from carga_excel import mostrar_modulo_carga
from usuarios import mostrar_modulo_usuarios

st.set_page_config(page_title='Refacciones Casanova', page_icon='🔧', layout='wide')
st.markdown('''<style>
.block-container {max-width: 1500px; padding-top: 2rem;}
[data-testid="stMetric"] {border: 1px solid #dbe3ed; border-radius: 12px; padding: 14px;}
[data-testid="stMetricLabel"] {white-space: normal;}
@media(max-width: 600px) {.block-container {padding-left: 1rem; padding-right: 1rem;}}
.inventario-grid {display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:12px; margin:8px 0 20px;}
.inventario-card {border:1px solid #dbe3ed; border-radius:12px; padding:14px; min-width:0; overflow-wrap:anywhere;}
.inventario-label {font-size:.85rem; margin-bottom:8px; opacity:.8;}
.inventario-value {font-size:1.15rem; font-weight:600; line-height:1.3;}
.inventario-sub {font-size:.95rem; margin-top:5px; opacity:.85;}
@media(max-width:1000px) {.inventario-grid {grid-template-columns:repeat(2,minmax(0,1fr));}}
@media(max-width:480px) {.inventario-grid {grid-template-columns:1fr;}}

.vehiculo-grid {display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;margin:8px 0 20px;}
.vehiculo-card {border:1px solid #dbe3ed;border-radius:14px;overflow:hidden;background:#fff;color:#192F59;min-width:0;box-shadow:0 3px 10px #192f590d;}
.vehiculo-head {background:#192F59;color:#fff;padding:12px 18px;font-size:.85rem;font-weight:600;letter-spacing:.04em;}
.vehiculo-body {padding:16px 18px;display:flex;flex-direction:column;gap:10px;}
.vehiculo-label {font-size:.78rem;color:#596b82;font-weight:500;}
.vehiculo-vin {font-family:monospace;font-size:clamp(1rem,2vw,1.35rem);font-weight:700;overflow-wrap:anywhere;}
.vehiculo-placa {background:#f0f4f8;border:1px solid #aebed0;border-radius:8px;padding:6px 16px;font-size:1.5rem;font-weight:750;letter-spacing:.08em;align-self:flex-start;overflow-wrap:anywhere;max-width:100%;}
.vehiculo-marca {font-size:1.65rem;font-weight:750;overflow-wrap:anywhere;}
.vehiculo-detalle {display:grid;grid-template-columns:1fr 1fr;gap:12px;border-top:1px solid #dbe3ed;padding-top:10px;}
.vehiculo-dato {font-size:1.2rem;font-weight:650;overflow-wrap:anywhere;}
@media(max-width:700px) {.vehiculo-grid {grid-template-columns:1fr;}}
</style>''', unsafe_allow_html=True)

MESES = ['Enero','Febrero','Marzo','Abril','Mayo','Junio','Julio','Agosto','Septiembre','Octubre','Noviembre','Diciembre']
ETIQUETAS = {'taller':'Taller','folio_ws':'Folio WS','serie':'Serie','placa':'Placa',
 'tipo_vehiculo':'Tipo de vehículo','marca':'Marca','linea':'Línea','version':'Versión',
 'modelo':'Modelo','area':'Área','actividad':'Actividad','refaccion':'Refacción',
 'cantidad':'Cantidad','comentarios':'Comentarios de origen','estatus_refaccion':'Estatus de origen',
 'persona_alta':'Persona Alta','fecha_alta':'Fecha de Alta','hora_alta':'Hora Alta',
 'codigo_refaccion':'Código de refacción','seguimiento':'Estatus de seguimiento',
 'orden_servicio':'Orden de Servicio','comentarios_seguimiento':'Comentarios de seguimiento','fecha_estimada_entrega':'Fecha estimada de entrega',
 'activo_en_base':'En base'}
COLUMNAS = list(ETIQUETAS)
RANGOS_ANTIGUEDAD = ['DE 0 A 3 DÍAS', 'DE 4 A 10 DÍAS', 'DE 11 A 20 DÍAS', 'MÁS DE 20 DÍAS']
COLORES_ANTIGUEDAD = ['#16A34A', '#2563EB', '#D97706', '#DC2626']


def calcular_antiguedad(base, hoy=None):
    base = base.copy()
    hoy = hoy or datetime.now(ZoneInfo('America/Mexico_City')).date()
    fechas = pd.to_datetime(base['fecha_alta'], errors='coerce').dt.normalize()
    dias = (pd.Timestamp(hoy) - fechas).dt.days
    dias = dias.where(dias.ge(0)).astype('Int64')
    base['dias_antiguedad'] = dias
    base['rango_antiguedad'] = pd.cut(dias.astype(float), [-1, 3, 10, 20, float('inf')], labels=RANGOS_ANTIGUEDAD).astype('object')
    return base


def vista_operativa(base):
    salida = vista(base)
    salida['Días de antigüedad'] = base['dias_antiguedad']
    salida['Rango de antigüedad'] = base['rango_antiguedad']
    return salida


def consultar(tabla, columnas='*', activo=False):
    # Paginación para no limitar la consulta a los primeros 1000 registros.
    cliente = obtener_conexion()
    filas = []
    inicio = 0
    while True:
        q = cliente.table(tabla).select(columnas)
        if activo:
            q = q.eq('activo_en_base', True)
        respuesta = q.order('id').range(inicio, inicio + 499).execute()
        lote = respuesta.data or []
        filas.extend(lote)
        if not lote:
            break
        inicio += len(lote)
    return pd.DataFrame(filas)


def cargar_base(activo=True):
    catalogo = consultar('catalogo_estatus')
    base = consultar('refacciones_pendientes', activo=activo)
    if not base.empty:
        nombres = dict(zip(catalogo.get('id', []), catalogo.get('nombre', [])))
        codigos = dict(zip(catalogo.get('id', []), catalogo.get('codigo', [])))
        base['seguimiento'] = base['estatus_seguimiento_id'].map(nombres).fillna('Sin estatus')
        base['codigo_seguimiento'] = base['estatus_seguimiento_id'].map(codigos).fillna('')
    return base, catalogo


def normalizar(valor):
    return re.sub(r'[^A-Z0-9]', '', str(valor or '').upper())


def exportar(df, nombre, key):
    salida = df.copy()
    for c in salida.columns:
        if isinstance(salida[c].dtype, pd.DatetimeTZDtype):
            salida[c] = salida[c].astype(str)
        elif salida[c].dtype == 'object':
            salida[c] = salida[c].map(lambda v: str(v) if isinstance(v, (dict,list)) else v)
    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine='xlsxwriter', engine_kwargs={'options': {'strings_to_formulas':False,'strings_to_urls':False}}) as writer:
        salida.to_excel(writer, index=False, sheet_name='Registros')
        hoja = writer.sheets['Registros']
        hoja.freeze_panes(1,0)
        if 'Fecha y hora del último cambio de estatus' in salida.columns:
            indice = salida.columns.get_loc('Fecha y hora del último cambio de estatus')
            formato = writer.book.add_format({'num_format': 'dd/mm/yyyy hh:mm:ss'})
            for fila, valor in enumerate(salida.iloc[:, indice], start=1):
                if pd.notna(valor):
                    hoja.write_datetime(fila, indice, valor.to_pydatetime(), formato)
        if len(salida.columns):
            hoja.autofilter(0,0,len(salida),len(salida.columns)-1)
            for i,c in enumerate(salida.columns):
                hoja.set_column(i,i,min(45,max(15,len(str(c))+2)))
    st.download_button('Descargar Excel', buffer.getvalue(), file_name=nombre+'.xlsx',
                       mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', key=key)


def vista(df):
    return df[[c for c in COLUMNAS if c in df.columns]].rename(columns=ETIQUETAS)


def agregar_auditoria_actualizacion(base, salida):
    salida = salida.copy()
    # El historial es consultable por todos los usuarios activos; los perfiles
    # de otros usuarios no necesariamente son visibles por las políticas RLS.
    nombres = {}
    if base['usuario_modificacion'].notna().any():
        try:
            historial = consultar('historial_refacciones',
                                  'id,usuario_id,usuario_nombre,tipo_movimiento')
            if not historial.empty:
                historial = historial[historial['tipo_movimiento'].eq('SEGUIMIENTO')]
                historial = historial.dropna(subset=['usuario_id','usuario_nombre'])
                nombres = dict(zip(historial['usuario_id'], historial['usuario_nombre']))
        except Exception:
            st.warning('No fue posible consultar los nombres del historial de seguimiento.')
    autores = base['usuario_modificacion'].map(nombres)
    autores = autores.fillna('Usuario no disponible').where(base['usuario_modificacion'].notna(), '—')
    fechas = pd.to_datetime(base['ultima_modificacion'], utc=True, errors='coerce', format='mixed')
    fechas = fechas.dt.tz_convert('America/Mexico_City').dt.strftime('%d/%m/%Y %H:%M:%S').fillna('—')
    salida['Última actualización por'] = autores
    salida['Fecha y hora de actualización'] = fechas
    return salida


def agregar_auditoria_estatus(base, salida):
    salida = salida.copy()
    col_usuario = 'Usuario del último cambio de estatus'
    col_fecha = 'Fecha y hora del último cambio de estatus'
    salida[col_usuario] = ''
    salida[col_fecha] = pd.NaT
    if base.empty:
        return salida
    historial = consultar('historial_refacciones',
        'id,refaccion_id,usuario_id,usuario_nombre,fecha_movimiento,datos_anteriores,datos_nuevos')
    if historial.empty:
        return salida
    ids = set(base['id'].astype(str))
    movimientos = []
    for r in historial.to_dict('records'):
        if str(r['refaccion_id']) not in ids:
            continue
        anterior, nuevo = r['datos_anteriores'], r['datos_nuevos']
        if not isinstance(anterior, dict) or not isinstance(nuevo, dict):
            continue
        if 'estatus_seguimiento_id' not in anterior or 'estatus_seguimiento_id' not in nuevo:
            continue
        if anterior['estatus_seguimiento_id'] == nuevo['estatus_seguimiento_id']:
            continue
        fecha = pd.to_datetime(r['fecha_movimiento'], utc=True, errors='coerce')
        if pd.isna(fecha):
            continue
        movimientos.append((fecha, int(r['id']), str(r['refaccion_id']), r))
    ultimos = {}
    for fecha, _, ref, r in sorted(movimientos, key=lambda x: (x[0], x[1])):
        ultimos[ref] = (fecha, r)
    autores, fechas = {}, {}
    for ref, (fecha, r) in ultimos.items():
        if pd.isna(r['usuario_id']):
            continue
        autores[ref] = r['usuario_nombre'] if pd.notna(r['usuario_nombre']) else 'Usuario no disponible'
        fechas[ref] = fecha.tz_convert('America/Mexico_City').tz_localize(None)
    salida[col_usuario] = base['id'].astype(str).map(autores).fillna('')
    salida[col_fecha] = pd.to_datetime(base['id'].astype(str).map(fechas), errors='coerce')
    return salida


def exportar_con_auditoria(base, salida, nombre, key):
    try:
        salida = agregar_auditoria_estatus(base, salida)
    except Exception as error:
        registrar_error('Consulta de auditoría de estatus', error)
        st.warning('No fue posible consultar el último cambio de estatus. El Excel se descargará sin esas dos columnas.')
    exportar(salida, nombre, key)


def dashboard():
    st.header('Dashboard general')
    base, catalogo = cargar_base()
    if base.empty:
        st.info('Aún no hay refacciones activas en la base.')
        return
    base['mes'] = pd.to_datetime(base['fecha_alta'], errors='coerce').dt.strftime('%Y-%m')
    base = calcular_antiguedad(base)
    pref = 'dash_barras_'
    st.session_state.setdefault(pref+'seleccion', None)
    st.session_state.setdefault(pref+'revision', 0)
    st.session_state.setdefault(pref+'antiguedad', None)

    def limpiar_seleccion():
        st.session_state[pref+'seleccion'] = None
        st.session_state[pref+'revision'] += 1

    def restablecer():
        limpiar_seleccion()
        st.session_state[pref+'estados'] = []
        st.session_state[pref+'meses'] = []
        st.session_state[pref+'antiguedad'] = None

    def etiqueta_mes(m):
        a, n = m.split('-')
        return f'{MESES[int(n)-1]} {a}'

    a,b = st.columns(2)
    estados = a.multiselect('Estatus de seguimiento', sorted(base['seguimiento'].unique()),
        placeholder='Todos los estatus', key=pref+'estados', on_change=limpiar_seleccion)
    meses = b.multiselect('Mes de solicitud', sorted(base['mes'].dropna().unique(), reverse=True),
        format_func=etiqueta_mes, placeholder='Todos los meses', key=pref+'meses', on_change=limpiar_seleccion)
    st.button('Restablecer filtros', key=pref+'reset', on_click=restablecer)
    universo = base.copy()
    if meses:
        universo = universo[universo['mes'].isin(meses)]
    if estados:
        universo = universo[universo['seguimiento'].isin(estados)]
    universo_edades = universo.copy()
    rango = st.session_state[pref+'antiguedad']
    if rango is not None:
        universo = universo[universo['rango_antiguedad'].eq(rango)]
    conteo = universo['seguimiento'].value_counts()
    elegido = st.session_state[pref+'seleccion']
    if elegido is not None and elegido not in conteo.index:
        limpiar_seleccion()
        elegido = None
    base = universo if elegido is None else universo[universo['seguimiento'].eq(elegido)]
    if elegido:
        st.caption('Filtro de gráfica: '+elegido)
    def distintos(c):
        return base[c].dropna().astype(str).str.strip().replace('',pd.NA).nunique()
    a,b = st.columns(2)
    a.metric('Refacciones en seguimiento', len(base))
    b.metric('Vehículos en seguimiento', distintos('serie'))
    a,b = st.columns(2)
    a.metric('Refacciones en tránsito', int(base['codigo_seguimiento'].map(normalizar).eq('TRANSITO').sum()))
    b.metric('Órdenes de servicio (WS)', distintos('folio_ws'))
    st.subheader('Antigüedad de refacciones')
    st.caption('Días naturales desde la fecha de alta. Selecciona un rango para filtrar; vuelve a pulsarlo para quitar el filtro.')
    edades = universo_edades if elegido is None else universo_edades[universo_edades['seguimiento'].eq(elegido)]
    def seleccionar_rango(valor):
        st.session_state[pref+'antiguedad'] = None if st.session_state[pref+'antiguedad'] == valor else valor
        limpiar_seleccion()
    columnas = st.columns(4)
    for i, (etiqueta, color) in enumerate(zip(RANGOS_ANTIGUEDAD, COLORES_ANTIGUEDAD)):
        cantidad = int(edades['rango_antiguedad'].eq(etiqueta).sum())
        porcentaje = 100 * cantidad / len(edades) if len(edades) else 0
        with columnas[i]:
            st.markdown(f'<div style="border:1px solid #dbe3ed;border-top:4px solid {color};border-radius:12px;padding:12px;min-height:110px"><div style="font-size:.8rem;font-weight:600">{etiqueta}</div><div style="font-size:1.8rem;font-weight:700;color:{color}">{cantidad:,}</div><div style="font-size:.85rem">{porcentaje:.2f}%</div></div>', unsafe_allow_html=True)
            st.button('Quitar filtro' if rango == etiqueta else 'Filtrar', key=f'{pref}edad_{i}', type='primary' if rango == etiqueta else 'secondary', on_click=seleccionar_rango, args=(etiqueta,), use_container_width=True)
    sin_fecha = int(edades['dias_antiguedad'].isna().sum())
    if sin_fecha:
        st.caption(f'Sin antigüedad válida (fecha ausente, inválida o futura): {sin_fecha:,}')
    if rango:
        st.caption('Filtro de antigüedad: ' + rango)
    if universo.empty:
        st.info('No hay coincidencias con los filtros seleccionados.')
        return
    colores = {}
    orden = {}
    if not catalogo.empty:
        for r in catalogo.to_dict('records'):
            orden[r['nombre']] = r.get('orden', 999)
            if isinstance(r.get('color'),str) and re.fullmatch(r'#[0-9a-fA-F]{6}',r['color']):
                colores[r['nombre']] = r['color']
    categorias = sorted(conteo.index.tolist(), key=lambda c:(orden.get(c,999),c))
    valores = [int(conteo[c]) for c in categorias]
    etiquetas = [f'{n:,} ({100*n/len(universo):.2f}%)' for n in valores]
    st.subheader('Refacciones por estatus de seguimiento')
    st.caption('Selecciona una barra para filtrar. Pulsa nuevamente la misma barra para quitar el filtro.')
    fig = go.Figure(go.Bar(
        x=valores, y=categorias, orientation='h', customdata=categorias,
        marker_color=[colores.get(c,'#64748B') if elegido in (None,c) else '#DCE1E7' for c in categorias],
        text=etiquetas, textposition='outside', cliponaxis=False,
        hovertemplate='%{y}: %{text}<extra></extra>'
    ))
    fig.update_layout(clickmode='event+select', dragmode=False,
        height=max(240,len(categorias)*55+70), margin=dict(l=10,r=105,t=15,b=30),
        showlegend=False, xaxis=dict(range=[0,max(valores)*1.12], fixedrange=True),
        yaxis=dict(autorange='reversed',fixedrange=True))
    evento = st.plotly_chart(fig, use_container_width=True,
        key=f"{pref}grafica_{st.session_state[pref+'revision']}",
        on_select='rerun', selection_mode='points', config={'displayModeBar':False})
    puntos = evento.selection.points
    if puntos:
        categoria = puntos[-1].get('y')
        if categoria in categorias:
            st.session_state[pref+'seleccion'] = None if elegido == categoria else categoria
            st.session_state[pref+'revision'] += 1
            st.rerun()

    # Alternativa accesible para barras muy pequeñas o pantallas táctiles.
    def seleccionar_categoria(categoria):
        actual = st.session_state[pref+'seleccion']
        st.session_state[pref+'seleccion'] = None if actual == categoria else categoria
        st.session_state[pref+'revision'] += 1

    st.caption('También puedes filtrar desde estas etiquetas:')
    for i, categoria in enumerate(categorias):
        st.button(f'{categoria} · {etiquetas[i]}', key=f'{pref}etiqueta_{i}',
            type='primary' if elegido == categoria else 'secondary',
            on_click=seleccionar_categoria, args=(categoria,), use_container_width=True)
    st.caption(f'Total de refacciones filtradas: {len(base):,}')
    exportar_con_auditoria(base, agregar_auditoria_actualizacion(base, vista_operativa(base)),'Dashboard_Refacciones','export_dashboard')


def editar(registro, catalogo):
    st.subheader('Actualizar seguimiento')
    actual = registro.get('estatus_seguimiento_id')
    autorizados = {
        'TALLER': {'DEVOLUCION_ALMACEN', 'CANCELADO'},
        'ALMACEN': {'DISPONIBLE_ALMACEN', 'ENTREGADO_TALLER', 'DEVOLUCION_PROVEEDOR', 'CANCELADO'},
        'ADQUISICIONES': {'TRANSITO'},
    }
    area = str(obtener_usuario().get('area') or '').upper().replace('É', 'E')
    opciones = catalogo.copy()
    if not opciones.empty:
        opciones = opciones[opciones['activo'].eq(True)]
        if not es_admin():
            opciones = opciones[opciones['codigo'].isin(autorizados.get(area, set()))]
        opciones = opciones.sort_values('orden')
    if actual not in list(opciones.get('id', [])):
        st.caption('Estatus actual: ' + str(registro.get('seguimiento') or 'Sin estatus'))
    nombres = dict(zip(opciones.get('id', []), opciones.get('nombre', [])))
    ids = list(nombres)
    permiso = puede_modificar_fecha_entrega()
    fecha = pd.to_datetime(registro.get('fecha_estimada_entrega'),errors='coerce')
    fecha = None if pd.isna(fecha) else fecha.date()
    orden_actual = registro.get('orden_servicio')
    orden_actual = '' if pd.isna(orden_actual) else str(orden_actual)
    comentarios_actuales = registro.get('comentarios_seguimiento')
    comentarios_actuales = '' if pd.isna(comentarios_actuales) else str(comentarios_actuales)
    if comentarios_actuales.strip().lower() == 'nan':
        comentarios_actuales = ''
    with st.form('editar_'+str(registro['id'])):
        estatus = st.selectbox('Estatus de seguimiento',ids,index=ids.index(actual) if actual in ids else None,format_func=lambda x:nombres[x], placeholder='Conservar estatus actual', disabled=not ids)
        orden = st.text_input('Orden de Servicio', value=orden_actual, disabled=not permiso)
        if not permiso:
            st.caption('Orden de Servicio editable únicamente por Adquisiciones y Admin.')
        comentarios = st.text_area('Comentarios de seguimiento',value=comentarios_actuales)
        entrega = st.date_input('Fecha estimada de entrega',value=fecha,disabled=not permiso,format='DD/MM/YYYY',min_value=date(1900,1,1),max_value=date(2100,12,31))
        if not permiso:
            st.caption('Fecha editable únicamente por Adquisiciones y Admin.')
        guardar = st.form_submit_button('Guardar seguimiento',type='primary')
    if guardar:
        if not sesion_activa():
            st.error('La sesión ya no está activa.')
            return
        cambios = {}
        if estatus is not None and estatus != actual:
            cambios['estatus_seguimiento_id'] = int(estatus)
        if comentarios != comentarios_actuales:
            cambios['comentarios_seguimiento'] = comentarios
        if permiso and puede_modificar_fecha_entrega() and entrega != fecha:
            cambios['fecha_estimada_entrega'] = entrega.isoformat() if entrega else None
        if permiso and puede_modificar_fecha_entrega() and orden.strip() != orden_actual:
            cambios['orden_servicio'] = orden.strip() or None
        if not cambios:
            st.info('No hay cambios para guardar.')
            return
        try:
            resultado = obtener_conexion().table('refacciones_pendientes').update(cambios).eq('id',registro['id']).eq('activo_en_base',True).execute()
            if not resultado.data:
                st.warning('No se confirmó la actualización. Verifica el registro y los permisos.')
                return
            st.session_state['aviso_seguimiento'] = 'Seguimiento actualizado correctamente.'
            st.session_state['limpiar_selector_refaccion'] = True
            st.rerun()
        except Exception:
            st.error('No fue posible guardar el seguimiento. Verifica los permisos y la conexión.')


def mostrar_tarjetas_inventario(base, inventario):
    series = sorted({normalizar_serie(v) for v in base['serie']} - {''})
    if not series:
        st.info('No hay series disponibles para consultar el inventario.')
        return
    if len(series) == 1:
        serie = series[0]
    else:
        serie = st.selectbox('Vehículo para consultar inventario', series,
                             index=None, placeholder='Selecciona una serie',
                             key='serie_tarjetas_inventario')
        if serie is None:
            return
    vehiculo = buscar_vehiculo(serie, inventario)
    if vehiculo is None:
        st.info('No se encontró información inequívoca para esta serie en el inventario.')
        return
    def valor(campo):
        dato = vehiculo.get(campo)
        return escape(str(dato).strip()) if pd.notna(dato) and str(dato).strip() else 'Sin dato'
    def mostrar_grupo(titulo, campos):
        st.subheader(titulo)
        tarjetas = []
        for etiqueta, campo in campos:
            sub = f'<div class="inventario-sub">{valor("subestatus")}</div>' if campo == 'estatus' else ''
            tarjetas.append(f'<div class="inventario-card"><div class="inventario-label">{etiqueta}</div><div class="inventario-value">{valor(campo)}</div>{sub}</div>')
        st.markdown('<div class="inventario-grid">' + ''.join(tarjetas) + '</div>', unsafe_allow_html=True)

    st.subheader('Datos del vehículo')
    st.markdown(
        f'<div class="vehiculo-grid">'
        f'<div class="vehiculo-card"><div class="vehiculo-head">IDENTIFICACIÓN VEHICULAR</div>'
        f'<div class="vehiculo-body"><div><div class="vehiculo-label">Serie (VIN)</div>'
        f'<div class="vehiculo-vin">{valor("serie")}</div></div>'
        f'<div class="vehiculo-label">Placa</div><div class="vehiculo-placa">{valor("placa")}</div></div></div>'
        f'<div class="vehiculo-card"><div class="vehiculo-head">CARACTERÍSTICAS DEL VEHÍCULO</div>'
        f'<div class="vehiculo-body"><div><div class="vehiculo-label">Marca</div>'
        f'<div class="vehiculo-marca">{valor("marca")}</div></div>'
        f'<div class="vehiculo-detalle"><div><div class="vehiculo-label">Línea</div>'
        f'<div class="vehiculo-dato">{valor("linea")}</div></div>'
        f'<div><div class="vehiculo-label">Modelo</div><div class="vehiculo-dato">{valor("modelo")}</div></div>'
        f'</div></div></div></div>', unsafe_allow_html=True
    )
    mostrar_grupo('Información del inventario vehicular', [('Unidad de negocio','unidad_negocio'),
                  ('Nombre cliente','nombre_cliente'), ('Almacén','almacen'),
                  ('Estatus / Subestatus','estatus')])


def refacciones():
    st.header('Consulta de refacciones')
    if 'aviso_seguimiento' in st.session_state:
        st.success(st.session_state.pop('aviso_seguimiento'))
    base,catalogo = cargar_base()
    if base.empty:
        st.info('No hay refacciones activas.')
        return
    base['mes'] = pd.to_datetime(base['fecha_alta'], errors='coerce').dt.strftime('%Y-%m')
    def etiqueta_mes(m):
        a, n = m.split('-')
        return f'{MESES[int(n)-1]} {a}'
    a,b = st.columns([2,1])
    texto = a.text_input('Buscar por WS, placa o serie',placeholder='Escribe una WS, placa o parte de la serie')
    meses = b.multiselect('Mes de solicitud', sorted(base['mes'].dropna().unique(), reverse=True),
                          format_func=etiqueta_mes, placeholder='Todos los meses', key='mes_refacciones')
    if meses:
        base = base[base['mes'].isin(meses)].copy()
    termino = normalizar(texto)
    if termino:
        mascara = pd.Series(False,index=base.index)
        for campo in ['folio_ws','placa','serie']:
            mascara |= base[campo].fillna('').map(normalizar).str.contains(termino,regex=False)
        base = base[mascara].copy()
    st.caption(f'{len(base):,} refacciones encontradas')
    if base.empty:
        return
    if st.checkbox('Complementar con inventario vehicular'):
        forzar = st.button('Actualizar inventario')
        inventario,mensaje,ok = obtener_inventario(forzar=forzar)
        if ok:
            st.caption(mensaje)
            mostrar_tarjetas_inventario(base, inventario)
        else:
            st.warning(mensaje)
    ocultas = ['serie','placa','tipo_vehiculo','marca','linea','version','modelo',
               'actividad','estatus_refaccion','persona_alta','fecha_alta',
               'hora_alta','codigo_refaccion','activo_en_base']
    visible = vista(base.drop(columns=ocultas, errors='ignore'))
    base = calcular_antiguedad(base)
    descargable = vista_operativa(base)
    descargable = agregar_auditoria_actualizacion(base, descargable)
    for columna in ('Última actualización por', 'Fecha y hora de actualización'):
        visible[columna] = descargable[columna]
    st.dataframe(visible,hide_index=True,use_container_width=True)
    exportar_con_auditoria(base, descargable,'Refacciones_en_seguimiento','export_refacciones')
    registros = {r['id']:r for r in base.to_dict('records')}
    def etiqueta_refaccion(i):
        r = registros[i]
        comentario = r.get('comentarios')
        comentario = '' if pd.isna(comentario) else ' '.join(str(comentario).split())
        return (f"{r['folio_ws']} | {r['refaccion']} | "
                f"{comentario or 'Sin comentarios de origen'} | "
                f"{r['fecha_alta']} {r['hora_alta']}")

    if st.session_state.pop('limpiar_selector_refaccion', False):
        st.session_state['selector_refaccion_seguimiento'] = None
    seleccionado = st.selectbox('Selecciona la refacción a actualizar',list(registros),index=None,
        format_func=etiqueta_refaccion,placeholder='Selecciona un registro',
        key='selector_refaccion_seguimiento')
    if seleccionado is not None:
        editar(registros[seleccionado],catalogo)


def fechas_locales(df, campo):
    if campo in df:
        df[campo] = pd.to_datetime(df[campo],utc=True,errors='coerce').dt.tz_convert('America/Mexico_City').dt.strftime('%d/%m/%Y %H:%M:%S')
    return df


def historico_refacciones():
    if not sesion_activa() or not es_admin():
        st.error('Acceso exclusivo del administrador.')
        return
    st.header('Histórico de refacciones')
    base,_ = cargar_base(activo=False)
    hist = consultar('historial_refacciones')
    if not hist.empty:
        if not base.empty:
            datos = base[['id','folio_ws','serie','placa','refaccion']].rename(columns={'id':'refaccion_id'})
            hist = hist.merge(datos,on='refaccion_id',how='left')
        hist = hist.sort_values('fecha_movimiento',ascending=False)
        hist = fechas_locales(hist,'fecha_movimiento')
        for origen, destino in [('datos_anteriores','Orden de Servicio anterior'),('datos_nuevos','Orden de Servicio nueva')]:
            hist[destino] = hist[origen].map(lambda d: d.get('orden_servicio') if isinstance(d, dict) else None) if origen in hist else None
        columnas = ['fecha_movimiento','usuario_nombre','tipo_movimiento','folio_ws','serie','placa','refaccion','estatus_anterior','estatus_nuevo','Orden de Servicio anterior','Orden de Servicio nueva','comentarios_anteriores','comentarios_nuevos','fecha_entrega_anterior','fecha_entrega_nueva','activo_anterior','activo_nuevo']
        visible = hist[[c for c in columnas if c in hist]].rename(columns={**ETIQUETAS,'fecha_movimiento':'Fecha de movimiento','usuario_nombre':'Usuario','tipo_movimiento':'Movimiento'})
        st.dataframe(visible,hide_index=True,use_container_width=True)
        # Conservar todas las columnas originales del Excel y ubicar las OC junto a los estatus.
        columnas_oc = ['Orden de Servicio anterior', 'Orden de Servicio nueva']
        columnas_excel = [c for c in hist.columns if c not in columnas_oc]
        posicion = columnas_excel.index('estatus_nuevo') + 1 if 'estatus_nuevo' in columnas_excel else len(columnas_excel)
        columnas_excel[posicion:posicion] = columnas_oc
        exportar(hist[columnas_excel],'Historial_refacciones','export_historial')
    else:
        st.info('No hay movimientos registrados.')
    st.subheader('Refacciones fuera de la base actual')
    if not base.empty:
        fuera = base[base['activo_en_base'].eq(False)]
        st.dataframe(vista(fuera),hide_index=True,use_container_width=True)
        exportar(vista(fuera),'Refacciones_fuera_de_base','export_fuera')


def historico_cargas():
    if not sesion_activa() or not es_admin():
        st.error('Acceso exclusivo del administrador.')
        return
    st.header('Histórico de cargas')
    hist = consultar('historial_cargas')
    if hist.empty:
        st.info('No hay cargas registradas.')
        return
    usuarios = consultar('usuarios','id,nombre')
    if not usuarios.empty:
        hist['usuario'] = hist['usuario_id'].map(dict(zip(usuarios['id'],usuarios['nombre']))).fillna(hist['usuario_id'])
    else:
        hist['usuario'] = hist['usuario_id']
    hist = fechas_locales(hist.sort_values('fecha_carga',ascending=False),'fecha_carga')
    visible = hist.drop(columns=['id','usuario_id'],errors='ignore')
    st.dataframe(visible,hide_index=True,use_container_width=True)
    exportar(visible,'Historial_cargas','export_cargas')


def cambiar_password_propia(actual, nueva, confirmacion):
    if not sesion_activa() or es_admin():
        return False, 'No tienes permisos para esta operación.'
    usuario = obtener_usuario()
    if usuario.get('area') not in ('TALLER', 'ALMACEN', 'ALMACÉN', 'ADQUISICIONES'):
        return False, 'No tienes permisos para esta operación.'
    if not actual or len(nueva) < 8:
        return False, 'Ingresa tu contraseña actual y una nueva de al menos 8 caracteres.'
    if nueva != confirmacion:
        return False, 'Las contraseñas nuevas no coinciden.'
    if actual == nueva:
        return False, 'La nueva contraseña debe ser diferente de la actual.'
    # Cliente independiente: no reemplaza la sesión de la aplicación.
    etapa = 'Verificación de contraseña actual'
    cliente = None
    try:
        cliente = crear_conexion()
        respuesta = cliente.auth.sign_in_with_password({
            'email': f"{usuario['nombre_usuario']}@refacciones.example",
            'password': actual})
        if not respuesta.user or str(respuesta.user.id) != str(usuario['id']):
            return False, 'No fue posible verificar tu identidad.'
        etapa = 'Actualización de contraseña propia'
        respuesta = cliente.auth.update_user({'password': nueva})
        if not respuesta.user or str(respuesta.user.id) != str(usuario['id']):
            return False, 'No fue posible confirmar el cambio de contraseña.'
        return True, 'Contraseña actualizada. Inicia sesión con tu nueva contraseña.'
    except Exception as error:
        registrar_error(etapa, error)
        if etapa == 'Verificación de contraseña actual':
            return False, 'No fue posible verificar la contraseña actual. Revisa tus datos o conexión.'
        return False, 'No fue posible confirmar el cambio. Intenta iniciar sesión o contacta al administrador.'
    finally:
        if cliente is not None:
            try:
                cliente.auth.sign_out({'scope': 'local'})
            except Exception:
                pass


def mostrar_cambio_password():
    if not sesion_activa() or es_admin():
        st.error('No tienes permisos para esta sección.')
        return
    st.header('Cambiar contraseña')
    st.caption('Actualiza tu propia contraseña de acceso.')
    with st.form('form_password_propia', clear_on_submit=True):
        actual = st.text_input('Contraseña actual', type='password')
        nueva = st.text_input('Nueva contraseña', type='password')
        confirmacion = st.text_input('Confirmar nueva contraseña', type='password')
        st.caption('La nueva contraseña debe contener al menos 8 caracteres.')
        guardar = st.form_submit_button('Cambiar contraseña', type='primary')
    if guardar:
        with st.spinner('Verificando y actualizando contraseña...'):
            ok, mensaje = cambiar_password_propia(actual, nueva, confirmacion)
        if ok:
            cerrar_sesion()
            st.session_state['aviso_password_propia'] = mensaje
            st.rerun()
        else:
            st.error(mensaje)


def login():
    st.title('🔧 Refacciones Casanova')
    st.caption('Control y seguimiento de refacciones')
    aviso = st.session_state.pop('aviso_password_propia', None)
    if aviso:
        st.success(aviso)
    with st.form('login'):
        usuario = st.text_input('Usuario')
        password = st.text_input('Contraseña',type='password')
        entrar = st.form_submit_button('Iniciar sesión',type='primary')
    if entrar:
        ok,mensaje = iniciar_sesion(usuario,password)
        if ok:
            st.rerun()
        else:
            st.error(mensaje)


def main():
    inicializar_sesion()
    if not sesion_activa():
        login()
        return
    usuario = obtener_usuario()
    st.title('🔧 Refacciones Casanova')
    st.caption('Control y seguimiento de refacciones')
    modulos = {'Dashboard':dashboard,'Refacciones':refacciones,'Cargar Excel':mostrar_modulo_carga}
    if es_admin():
        modulos['Histórico de refacciones'] = historico_refacciones
        modulos['Histórico de cargas'] = historico_cargas
        modulos['Administración de usuarios'] = mostrar_modulo_usuarios
    elif usuario.get('area') in ('TALLER', 'ALMACEN', 'ALMACÉN', 'ADQUISICIONES'):
        modulos['Cambiar contraseña'] = mostrar_cambio_password
    with st.sidebar:
        st.subheader('Menú principal')
        st.write(usuario.get('nombre') or usuario.get('nombre_usuario'))
        st.caption(str(usuario.get('area') or ''))
        modulo = st.radio('Navegación',list(modulos),label_visibility='collapsed')
        if st.button('Cerrar sesión',use_container_width=True):
            cerrar_sesion()
            st.rerun()
    try:
        modulos[modulo]()
    except Exception:
        st.error('No fue posible completar la consulta. Verifica la conexión, la configuración y los permisos de Supabase.')


if __name__ == '__main__':
    main()
