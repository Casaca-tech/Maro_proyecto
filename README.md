# Maro_proyecto
Comandos para levantar BD SQL y Posterior a ello realizar Migraciones
DROP DATABASE IF EXISTS gestion_inventario;
CREATE DATABASE gestion_inventario CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;CREATE USER IF NOT EXISTS 'maro_user'@'localhost' IDENTIFIED BY 'ELIGE_UNA_CLAVE';

GRANT ALL PRIVILEGES ON gestion_inventario.* TO 'maro_user'@'localhost';
GRANT ALL PRIVILEGES ON `test_gestion_inventario`.* TO 'maro_user'@'localhost';
FLUSH PRIVILEGES;
(Recordar que estas credenciales van de la mano con el .env posteriormente)


python manage.py check
python manage.py makemigrations
python manage.py migrate
python manage.py loaddata roles categorias configuracion
python manage.py createsuperuser
python manage.py crear_usuarios_demo          (al correr este comando automaticamente se creran por defecto los usuarios de la tabla inferior con dichas 
python manage.py test                         Credenciales)
python manage.py runserver

ROL	          Usuario        Correo        Contraseña
Administrador admin_maro     admin@maro.cl Maro2026!Demo

Encargado de  bodega_maro    bodega@maro.cl Maro2026!Demo
bodega

Comprador    comprador_maro  compras@maro.cl Maro2026!Demo

Auditor      auditor_maro    auditor@maro.cl Maro2026!Demo

Administrador tu (createsuperuser) el que registraste el que elegiste
