"""Configure PyMySQL as Django's MySQL-compatible database driver."""

import pymysql

pymysql.install_as_MySQLdb()
