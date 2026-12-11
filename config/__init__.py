import pymysql
from django.db.backends.base.base import BaseDatabaseWrapper
from django.db.backends.mysql.features import DatabaseFeatures

pymysql.install_as_MySQLdb()

# Bypass pengecekan versi MariaDB 10.11+
BaseDatabaseWrapper.check_database_version_supported = lambda self: None

# Nonaktifkan RETURNING clause untuk MariaDB 10.4
DatabaseFeatures.can_return_columns_from_insert = False
DatabaseFeatures.can_return_rows_from_bulk_insert = False