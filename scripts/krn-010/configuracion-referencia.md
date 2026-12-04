# Configuración estática de referencia

Consulta estas entradas al comparar la configuración del destino. La guía de
integración indica cómo ejecutar los configuradores y conservar datos locales.

| Archivo | Referencia |
| --- | --- |
| /etc/fstab | UUID=<UUID_EXT4_VERIFICADO> / ext4 defaults 0 1 |
| /etc/hostname | El hostname verificado de la copia de Kiara |
| /etc/hosts | localhost en 127.0.0.1 o ::1, más un nombre local coherente con el hostname |
| /etc/locale.conf | LANG=es_HN.UTF-8 cuando ese locale esté generado y sea el previsto para el destino |
| /etc/nsswitch.conf | Política del capítulo 8.5 del libro LFS 13.1-systemd y módulos presentes |

La política NSS que genera el configurador cuando el archivo falta es:

~~~text
passwd: files systemd
group: files systemd
shadow: files systemd
hosts: mymachines resolve [!UNAVAIL=return] files myhostname dns
networks: files
protocols: files
services: files
ethers: files
rpc: files
~~~

Consulta [Glibc en LFS 13.1-systemd](https://www.linuxfromscratch.org/lfs/view/13.1-systemd/chapter08/glibc.html)
y las [asignaciones de cuentas y grupos](referencia-lfs.json).
