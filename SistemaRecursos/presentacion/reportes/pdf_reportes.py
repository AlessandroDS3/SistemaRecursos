"""Exportación en PDF de reportes e historiales."""

from datetime import date, datetime, timezone
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.platypus import (
    CondPageBreak, LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle, Table, PageBreak,
)

from dominio.compartido.validacion import LIMA
from presentacion.reportes.graficos_reportes import preparar_graficos
from presentacion.reportes.dibujos_reportes import dibujar_graficos_de_reporte
from presentacion.reportes.formatos_reportes import (
    CampoVistaReporte, etiqueta_cierre_sancion, etiqueta_reporte, presentar_reporte, valor_reporte,
)


CUERPO = ParagraphStyle(
    'CeldaReporte', fontName='Helvetica', fontSize=8, leading=10.5,
    alignment=TA_LEFT, splitLongWords=True,
)
ENCABEZADO = ParagraphStyle('EncabezadoReporte', parent=CUERPO, fontName='Helvetica-Bold')
TITULO = ParagraphStyle(
    'TituloReporte', fontName='Helvetica-Bold', fontSize=17, leading=21,
)
TEXTO = ParagraphStyle('TextoReporte', parent=CUERPO, fontSize=10, leading=14)
SECCION = ParagraphStyle(
    'SeccionReporte', parent=TEXTO, fontName='Helvetica-Bold', fontSize=13,
    leading=17, spaceBefore=14, spaceAfter=6, keepWithNext=True,
    textColor=colors.HexColor('#620021'),
)
SUBTITULO = ParagraphStyle(
    'SubtituloReporte', parent=TEXTO, fontName='Helvetica-Bold', spaceBefore=9,
    spaceAfter=4, keepWithNext=True,
)
TITULO_CRONOLOGIA = ParagraphStyle(
    'TituloCronologia', parent=SECCION, keepWithNext=False,
)


def _texto_pdf(valor):
    return escape(str(valor)).replace('\r\n', '\n').replace('\n', '<br/>')


def _formatear_fecha_pdf_en_lima(valor):
    if valor is None:
        return '-'
    if valor.tzinfo is None:
        valor = valor.replace(tzinfo=timezone.utc)
    return valor.astimezone(LIMA).strftime('%d/%m/%Y %H:%M')


def _formatear_celda_del_reporte_pdf(fila, columna):
    valor = fila.get(columna.nombre)
    if valor is None or valor == '':
        return '-'
    if isinstance(valor, datetime):
        return _formatear_fecha_pdf_en_lima(valor).replace(' ', '<br/>')
    if isinstance(valor, date):
        return valor.strftime('%d/%m/%Y')
    if columna.formato == 'persona':
        partes = [_texto_pdf(valor), 'DNI: ' + _texto_pdf(fila['dni_persona'])]
        if fila.get('participantes_adicionales'):
            partes.append('Otros participantes: ' + _texto_pdf(fila['participantes_adicionales']))
        return '<br/>'.join(partes)
    if columna.formato == 'bien':
        return _texto_pdf(valor) + '<br/>' + _texto_pdf(fila['recurso'])
    if columna.formato in ('prestamo', 'reserva'):
        texto = '#' + _texto_pdf(valor)
        if fila.get('tipo_prestamo'):
            texto += '<br/>' + _texto_pdf(etiqueta_reporte(fila['tipo_prestamo']))
        return texto
    if columna.formato in ('estado', 'etiqueta'):
        return _texto_pdf(etiqueta_reporte(valor))
    return _texto_pdf(valor_reporte(valor, columna.formato))


def _calcular_peso_de_columna_pdf(columna):
    if columna.formato == 'persona':
        return 2.5
    if columna.formato in ('bien', 'inventario'):
        return 1.8
    if columna.formato in ('fecha', 'dia'):
        return 1.3
    if columna.nombre in ('motivo', 'observacion', 'observaciones_devolucion',
                          'justificacion_cierre', 'condiciones', 'incidencia_cierre'):
        return 2.3
    if columna.nombre in ('recurso', 'registrado_por', 'marca', 'modelo'):
        return 1.5
    if columna.formato in ('prestamo', 'reserva', 'numero'):
        return 0.8
    return 1.2


def _preparar_documento_pdf(titulo, generado_en):
    salida = BytesIO()
    documento = SimpleDocTemplate(
        salida,
        pagesize=landscape(A4),
        leftMargin=28,
        rightMargin=28,
        topMargin=28,
        bottomMargin=32,
        title=titulo,
        author='Sistema de préstamos escolares',
    )
    fecha = _formatear_fecha_pdf_en_lima(generado_en or datetime.now(LIMA))
    contenido = [
        Paragraph(_texto_pdf(titulo), TITULO),
        Spacer(1, 5),
        Paragraph(f'Fecha de generación: {fecha} (Lima)', TEXTO),
        Spacer(1, 14),
    ]
    return documento, salida, contenido


def _tabla_pdf(columnas, filas, ancho, mensaje_vacio='No hay resultados para estos filtros.'):
    pesos = [_calcular_peso_de_columna_pdf(c) for c in columnas]
    minimos = [
        max(stringWidth(palabra, 'Helvetica-Bold', 8) for palabra in c.etiqueta.split()) + 12
        for c in columnas
    ]
    restante = ancho - sum(minimos)
    anchos = [minimo + restante * peso / sum(pesos) for minimo, peso in zip(minimos, pesos)]
    datos = [[Paragraph(_texto_pdf(c.etiqueta), ENCABEZADO) for c in columnas]]
    for fila in filas:
        datos.append([Paragraph(_formatear_celda_del_reporte_pdf(fila, c), CUERPO) for c in columnas])

    estilos = [
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#eeeeee')),
        ('GRID', (0, 0), (-1, -1), 0.4, colors.HexColor('#b8b8b8')),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 5),
        ('RIGHTPADDING', (0, 0), (-1, -1), 5),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
    ]
    if not filas:
        datos.append(
            [Paragraph(_texto_pdf(mensaje_vacio), CUERPO)]
            + [''] * (len(columnas) - 1)
        )
        estilos.append(('SPAN', (0, 1), (-1, 1)))
    return LongTable(
        datos,
        colWidths=anchos,
        repeatRows=1,
        hAlign='LEFT',
        splitByRow=1,
        splitInRow=1,
        style=TableStyle(estilos),
    )


def _pie_pagina(canvas, doc):
    canvas.saveState()
    canvas.setFont('Helvetica', 8)
    canvas.setFillColor(colors.HexColor('#666666'))
    canvas.drawRightString(doc.pagesize[0] - doc.rightMargin, 17, f'Página {doc.page}')
    canvas.restoreState()


def generar_pdf_reporte(filtro, filas, generado_en=None):
    reporte = presentar_reporte(filtro.tipo)
    titulo = 'Bienes prestados' if filtro.tipo == 'prestamos' else reporte.titulo
    documento, salida, contenido = _preparar_documento_pdf(titulo, generado_en)
    graficos = preparar_graficos(filtro.tipo, filas)
    if graficos and filas:
        tarjetas = []
        for nombre, serie, dibujo in zip(
            (graficos['titulo'], graficos['titulo_barras']),
            (graficos['circular'], graficos['barras']), dibujar_graficos_de_reporte(graficos),
        ):
            leyenda = '<br/>'.join(
                f'{i + 1}. {_texto_pdf(item["etiqueta"])}: <b>{item["cantidad"]}</b> ({item["porcentaje"]} %)'
                for i, item in enumerate(serie['elementos'])
            )
            tarjetas.append([
                Paragraph(_texto_pdf(nombre), SECCION),
                Paragraph(f'Total: {serie["total"]} {_texto_pdf(graficos["unidad"])}', TEXTO),
                dibujo, Paragraph(leyenda, CUERPO),
            ])
        contenido.append(Table([tarjetas], colWidths=[(documento.width - 12) / 2] * 2,
                               style=TableStyle([('VALIGN', (0, 0), (-1, -1), 'TOP')])))
        contenido.append(PageBreak())
    else:
        contenido.append(Paragraph('No hay datos para mostrar.', TEXTO))
    contenido.append(Paragraph('Detalle de resultados', SECCION))
    columnas = [c for c in reporte.columnas if c.en_tabla]
    contenido.append(_tabla_pdf(columnas, filas, documento.width - 12))
    documento.build(contenido, onFirstPage=_pie_pagina, onLaterPages=_pie_pagina)
    return salida.getvalue()


def _formatear_datos_de_ficha_pdf(campos):
    return Paragraph(
        '<br/>'.join(f'<b>{etiqueta}:</b> {_texto_pdf(valor)}' for etiqueta, valor in campos if valor),
        TEXTO,
    )


def _ficha_historial(sujeto, por_bien):
    if por_bien:
        return [
            ('Bien material', f"{sujeto['codigo_inventario']} · {sujeto['recurso']}"),
            ('Categoría', sujeto['categoria']),
            ('Identificador del sistema', sujeto.get('identificador_sistema')),
            ('Número de serie', sujeto['numero_serie']),
            ('Ubicación', sujeto['ubicacion']),
            ('Estado actual del bien', etiqueta_reporte(sujeto['estado'])),
        ]
    return [
        ('Persona', sujeto['nombre_completo']),
        ('DNI', sujeto['dni']),
        ('CUI', sujeto.get('cui')),
        ('Estado de la persona', etiqueta_reporte(sujeto['estado'])),
    ]


def _detalle_prestamo_pdf(detalle):
    recibido = detalle['recibido_por'] or (
        'No registrado' if detalle['fecha_devolucion'] else 'Pendiente'
    )
    if detalle['dni_encargado_devolucion']:
        recibido += f"\nDNI: {detalle['dni_encargado_devolucion']}"
    condiciones = [f"Condición de entrega: {etiqueta_reporte(detalle['condicion_entrega'])}"]
    if detalle['observaciones_entrega']:
        condiciones.append(detalle['observaciones_entrega'])
    if detalle['condicion_devolucion']:
        condiciones.append(f"Condición de devolución: {etiqueta_reporte(detalle['condicion_devolucion'])}")
    if detalle.get('evaluacion_danio'):
        condiciones.append(etiqueta_reporte(detalle['evaluacion_danio']))
    if detalle['observaciones_devolucion']:
        condiciones.append(detalle['observaciones_devolucion'])
    return dict(detalle, recibido=recibido, condiciones='\n'.join(condiciones))


def _construir_ficha_de_prestamo_pdf(prestamo, ancho):
    titulo = ' · '.join((
        f"Préstamo #{prestamo['id_prestamo']}",
        etiqueta_reporte(prestamo['tipo_prestamo']),
        'Estado actual: ' + etiqueta_reporte(prestamo['estado_prestamo_actual']),
    ))
    entregado = prestamo['entregado_por'] or 'No registrado'
    datos = [
        ('Solicitante', f"{prestamo['solicitante']} · DNI: {prestamo['dni_persona']}"),
        ('Entregado por', f"{entregado} · DNI: {prestamo['dni_encargado']}"),
        ('Fecha de entrega', _formatear_fecha_pdf_en_lima(prestamo['fecha_entrega'])),
        ('Otros participantes', prestamo['participantes_adicionales']),
        ('Observaciones', prestamo['observaciones_prestamo']),
    ]
    columnas = (
        CampoVistaReporte('codigo_inventario', 'Código de inventario', 'bien'),
        CampoVistaReporte('situacion', 'Situación del bien', 'estado'),
        CampoVistaReporte('fecha_limite_devolucion', 'Fecha límite de devolución', 'fecha'),
        CampoVistaReporte('fecha_devolucion', 'Fecha de devolución', 'fecha'),
        CampoVistaReporte('recibido', 'Recibido por'),
        CampoVistaReporte('condiciones', 'Condiciones y observaciones'),
    )
    filas = [_detalle_prestamo_pdf(detalle) for detalle in prestamo['detalles']]
    return [
        Paragraph(_texto_pdf(titulo), SUBTITULO),
        _formatear_datos_de_ficha_pdf(datos),
        Spacer(1, 6),
        _tabla_pdf(columnas, filas, ancho),
    ]


def _tabla_sanciones_pdf(sanciones, ancho):
    columnas = (
        CampoVistaReporte('sancion', 'Sanción'),
        CampoVistaReporte('prestamo_bien', 'Préstamo y bien'),
        CampoVistaReporte('fecha', 'Fecha', 'fecha'),
        CampoVistaReporte('estado', 'Estado actual', 'estado'),
        CampoVistaReporte('incidencia_cierre', 'Motivo y cierre'),
    )
    filas = []
    for sancion in sanciones:
        textos = [sancion['motivo']] if sancion.get('motivo') else []
        cierre = etiqueta_cierre_sancion(sancion)
        if cierre:
            fecha = _formatear_fecha_pdf_en_lima(sancion['fecha_cierre'])
            operador = sancion.get('cerrado_por')
            textos.append(f'{cierre}: {fecha}' + (f' · {operador}' if operador else ''))
            if sancion.get('justificacion_cierre'):
                textos.append(sancion['justificacion_cierre'])
        filas.append(dict(
            sancion,
            sancion=f"#{sancion['id_sancion']}",
            prestamo_bien=f"#{sancion['id_prestamo']} · {sancion['codigo_inventario']}",
            incidencia_cierre='\n'.join(textos),
        ))
    return _tabla_pdf(columnas, filas, ancho)


def _tabla_reservas_pdf(reservas, ancho):
    columnas = (
        CampoVistaReporte('reserva', 'Reserva'),
        CampoVistaReporte('recurso_asignado', 'Recurso'),
        CampoVistaReporte('solicitante', 'Solicitante', 'persona'),
        CampoVistaReporte('fecha_solicitud', 'Fecha de solicitud', 'fecha'),
        CampoVistaReporte('fecha_requerida', 'Fecha requerida de retiro', 'fecha'),
        CampoVistaReporte('estado', 'Estado actual', 'estado'),
    )
    filas = [
        dict(
            reserva,
            reserva=f"#{reserva['id_reserva']}",
            recurso_asignado='\n'.join(
                f"{bien['recurso']} · {bien['codigo_inventario'] or 'Sin bien asignado'}"
                for bien in reserva['bienes']
            ),
        )
        for reserva in reservas
    ]
    return _tabla_pdf(columnas, filas, ancho)


def generar_pdf_historial(historial, generado_en=None):
    filtro = historial['filtro']
    titulo = 'Mi historial de préstamos' if historial['propio'] else filtro.definicion.titulo
    documento, salida, contenido = _preparar_documento_pdf(titulo, generado_en)
    ancho = documento.width - 12
    sujeto = historial['sujeto']
    if sujeto:
        contenido.append(_formatear_datos_de_ficha_pdf(_ficha_historial(sujeto, filtro.tipo == 'historial_bien')))
        contenido.append(Paragraph('Resumen', SECCION))
        columnas_resumen = (
            CampoVistaReporte('prestamos', 'Préstamos'),
            CampoVistaReporte('pendientes', 'Bienes pendientes de devolución'),
            CampoVistaReporte('eventos', 'Eventos'),
        )
        contenido.append(_tabla_pdf(columnas_resumen, [historial['resumen']], ancho))
        contenido.append(CondPageBreak(90))
        contenido.append(Paragraph('Cronología', TITULO_CRONOLOGIA))
        columnas = [c for c in presentar_reporte(filtro.tipo).columnas if c.en_tabla]
        contenido.append(_tabla_pdf(columnas, historial['filas'], ancho, 'No hay eventos registrados.'))
        contenido.append(Paragraph('Préstamos', SECCION))
        for prestamo in historial['prestamos_agrupados']:
            contenido.extend(_construir_ficha_de_prestamo_pdf(prestamo, ancho))
        if not historial['prestamos_agrupados']:
            contenido.append(Paragraph('No hay préstamos registrados.', TEXTO))
        if not historial['propio'] and historial['reservas']:
            contenido.append(Paragraph('Reservas', SECCION))
            contenido.append(_tabla_reservas_pdf(historial['reservas'], ancho))

        if not historial['propio']:
            contenido.append(Paragraph('Ampliaciones', SECCION))
            columnas_ampliaciones = tuple(CampoVistaReporte(n, e) for n, e in (
                ('id_solicitud', 'Solicitud de ampliación'), ('id_prestamo', 'Préstamo'),
                ('codigo_inventario', 'Código de inventario'), ('estado', 'Estado'), ('resuelto_por', 'Resuelto por')))
            contenido.append(_tabla_pdf(columnas_ampliaciones, historial.get('ampliaciones', []), ancho))
        if historial['sanciones']:
            contenido.append(Paragraph('Sanciones', SECCION))
            contenido.append(_tabla_sanciones_pdf(historial['sanciones'], ancho))

    else:
        contenido.append(Paragraph('Selecciona un bien o una persona para descargar su historial.', TEXTO))
    documento.build(contenido, onFirstPage=_pie_pagina, onLaterPages=_pie_pagina)
    return salida.getvalue()
