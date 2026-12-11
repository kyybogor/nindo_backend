from rest_framework import serializers
from .models import TbUser


class TbUserSerializer(serializers.ModelSerializer):
    class Meta:
        model = TbUser
        fields = ['id_user', 'nm_user', 'email_user', 'grup', 'id_cabang']


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField(required=True)
    password = serializers.CharField(required=True)
