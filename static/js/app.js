/* Comportamiento de la interfaz: mensajes, modales y detalle de órdenes */
document.addEventListener('DOMContentLoaded', function () {

    // 1. Los mensajes desaparecen solos a los 6 segundos
    document.querySelectorAll('.alert[data-autohide]').forEach(function (el) {
        setTimeout(function () { el.style.display = 'none'; }, 6000);
    });

    // 2. MODALES (agregar stock, quitar stock, anular movimiento)
    function abrirModal(id, origen) {
        var modal = document.getElementById(id);
        if (!modal) { return; }
        var form = modal.querySelector('form');
        if (origen.dataset.action && form) { form.action = origen.dataset.action; }
        var nombre = modal.querySelector('.js-nombre');
        if (nombre) { nombre.textContent = origen.dataset.nombre || ''; }

        // En "Quitar stock" solo se muestran los lotes del producto elegido
        var select = modal.querySelector('select[data-filtra-por-producto]');
        if (select) {
            var primero = null;
            Array.prototype.forEach.call(select.options, function (op) {
                var ok = op.dataset.producto === origen.dataset.productoId;
                op.hidden = !ok;
                op.disabled = !ok;
                if (ok && !primero) { primero = op; }
            });
            select.value = primero ? primero.value : '';
            var aviso = modal.querySelector('.js-sin-lotes');
            if (aviso) { aviso.style.display = primero ? 'none' : 'block'; }
        }
        modal.classList.add('open');
        var campo = modal.querySelector('input:not([type=hidden]), select');
        if (campo) { campo.focus(); }
    }

    function cerrarModales() {
        document.querySelectorAll('.modal-overlay.open').forEach(function (m) { m.classList.remove('open'); });
    }

    document.querySelectorAll('[data-modal-open]').forEach(function (btn) {
        btn.addEventListener('click', function () { abrirModal(btn.dataset.modalOpen, btn); });
    });
    document.querySelectorAll('[data-modal-close]').forEach(function (btn) {
        btn.addEventListener('click', cerrarModales);
    });
    document.querySelectorAll('.modal-overlay').forEach(function (overlay) {
        overlay.addEventListener('click', function (e) { if (e.target === overlay) { cerrarModales(); } });
    });
    document.addEventListener('keydown', function (e) { if (e.key === 'Escape') { cerrarModales(); } });

    // 3. ÓRDENES DE COMPRA: agregar / quitar filas del detalle (formset de Django)
    var contenedor = document.getElementById('filas-detalle');
    var botonAgregar = document.getElementById('agregar-fila');
    if (contenedor && botonAgregar) {
        var prefijo = contenedor.dataset.prefix;
        var total = document.getElementById('id_' + prefijo + '-TOTAL_FORMS');

        botonAgregar.addEventListener('click', function () {
            var indice = parseInt(total.value, 10);
            var html = document.getElementById('fila-vacia').innerHTML.replace(/__prefix__/g, indice);
            contenedor.insertAdjacentHTML('beforeend', html);
            total.value = indice + 1;
        });

        contenedor.addEventListener('click', function (e) {
            var boton = e.target.closest('.quitar-fila');
            if (!boton) { return; }
            var fila = boton.closest('tr');
            var borrar = fila.querySelector('input[type=checkbox][name$="-DELETE"]');
            if (borrar) { borrar.checked = true; }
            fila.style.display = 'none';
        });
    }
});
