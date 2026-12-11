import hashlib
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework import status
from api.models.user import TbUser
from .serializers import TbUserSerializer


@api_view(['POST'])
def login_view(request):
    """
    API Login User
    Body Payload:
    - username / id_user: ID User pada tb_user
    - password / pass_user: Password pada tb_user
    """
    try:
        data = request.data
        username = data.get('username') or data.get('id_user')
        password = data.get('password') or data.get('pass_user')

        if not username or not password:
            return Response({
                'status': False,
                'message': 'Username (id_user) dan password (pass_user) wajib diisi.'
            }, status=status.HTTP_400_BAD_REQUEST)

        try:
            user = TbUser.objects.get(id_user=username)
        except TbUser.DoesNotExist:
            return Response({
                'status': False,
                'message': 'ID User atau Password tidak sesuai.'
            }, status=status.HTTP_400_BAD_REQUEST)

        # Verifikasi hash password (Plain, MD5, SHA256)
        pass_md5 = hashlib.md5(password.encode('utf-8')).hexdigest()
        pass_sha256 = hashlib.sha256(password.encode('utf-8')).hexdigest()

        if user.pass_user in [password, pass_md5, pass_sha256]:
            # Simpan nilai session jika middleware session aktif
            if hasattr(request, 'session'):
                request.session['id_user'] = user.id_user
                request.session['nm_user'] = user.nm_user or ''
                request.session['grup'] = user.grup or ''

            serializer = TbUserSerializer(user)
            return Response({
                'status': True,
                'message': 'Login berhasil',
                'data': serializer.data
            }, status=status.HTTP_200_OK)

        return Response({
            'status': False,
            'message': 'ID User atau Password tidak sesuai.'
        }, status=status.HTTP_400_BAD_REQUEST)

    except Exception as e:
        return Response({
            'status': False,
            'message': f'Terjadi kesalahan server: {str(e)}'
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['GET'])
def get_session_view(request):
    """
    API untuk mendapatkan data session login saat ini
    """
    session_data = {}
    if hasattr(request, 'session'):
        session_data = {
            'id_user': request.session.get('id_user'),
            'nm_user': request.session.get('nm_user'),
            'grup': request.session.get('grup'),
        }

    return Response({
        'status': True,
        'session': session_data
    })
