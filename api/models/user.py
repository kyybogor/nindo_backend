from django.db import models


class TbUser(models.Model):
    id_user = models.CharField(max_length=30, primary_key=True, db_column='id_user')
    pass_user = models.CharField(max_length=300, db_column='pass_user')
    nm_user = models.CharField(max_length=30, null=True, blank=True, db_column='nm_user')
    email_user = models.CharField(max_length=30, null=True, blank=True, db_column='email_user')
    dibuat_tgl = models.DateField(null=True, blank=True, db_column='dibuat_tgl')
    grup = models.CharField(max_length=10, db_column='grup')
    id_cabang = models.CharField(max_length=50, db_column='id_cabang')

    class Meta:
        managed = False
        db_table = 'tb_user'

    def __str__(self):
        return f"{self.id_user} - {self.nm_user}"
