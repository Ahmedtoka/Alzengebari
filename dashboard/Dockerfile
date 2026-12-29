FROM php:8.4-apache
RUN a2enmod rewrite && sed -ri 's!/var/www/html!/var/www/dashboard/public!g' /etc/apache2/sites-available/000-default.conf \
 && printf 'ServerTokens Prod\nServerSignature Off\nServerName panel\n' > /etc/apache2/conf-enabled/panel.conf \
 && mkdir -p /data && chown www-data:www-data /data
COPY . /var/www/dashboard
VOLUME /data
