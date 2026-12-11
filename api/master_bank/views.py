from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework import status
from django.db import connection


@api_view(['GET'])
def get_master_bank(request):
    """
    Mengambil daftar bank dari tabel m_bank.
    Query native: SELECT * FROM m_bank ORDER BY nama_bank ASC
    """
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT id, nama_bank, no_rekening FROM m_bank ORDER BY nama_bank ASC")
            columns = [col[0] for col in cursor.description]
            rows = cursor.fetchall()
            data = [dict(zip(columns, row)) for row in rows]

        return Response({
            'status': True,
            'data': data
        }, status=status.HTTP_200_OK)
    except Exception as e:
        return Response({
            'status': False,
            'message': f'Gagal mengambil data bank: {str(e)}'
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['POST'])
def save_master_bank(request):
    """
    Tambah baru (Insert) atau Edit (Update) data Master Bank pada tabel m_bank
    Sesuai aksi save pada bank.php
    """
    try:
        data = request.data
        id_bank = data.get('id_bank') or data.get('id')
        nama_bank = str(data.get('nama_bank', '')).strip()
        no_rekening = str(data.get('no_rekening', '')).strip()

        if not nama_bank:
            return Response({
                'status': False,
                'message': 'Nama bank wajib diisi.'
            }, status=status.HTTP_400_BAD_REQUEST)

        with connection.cursor() as cursor:
            if not id_bank:
                # INSERT BARU
                cursor.execute("""
                    INSERT INTO m_bank(nama_bank, no_rekening)
                    VALUES (%s, %s)
                """, [nama_bank, no_rekening])

                return Response({
                    'status': True,
                    'message': 'Save Data Success'
                }, status=status.HTTP_200_OK)
            else:
                # UPDATE DATA EXISTING
                cursor.execute("""
                    UPDATE m_bank 
                    SET nama_bank=%s, no_rekening=%s 
                    WHERE id=%s
                """, [nama_bank, no_rekening, id_bank])

                return Response({
                    'status': True,
                    'message': 'Save Data Success'
                }, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({
            'status': False,
            'message': f'Gagal menyimpan data bank: {str(e)}'
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['POST'])
def delete_master_bank(request):
    """
    Hapus data Master Bank dari tabel m_bank
    Sesuai aksi delete pada bank.php
    """
    try:
        data = request.data
        id_bank = data.get('id_bank') or data.get('id_hapus') or data.get('id')

        if not id_bank:
            return Response({
                'status': False,
                'message': 'ID bank wajib diisi untuk menghapus.'
            }, status=status.HTTP_400_BAD_REQUEST)

        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM m_bank WHERE id=%s", [id_bank])

        return Response({
            'status': True,
            'message': 'Delete Data Success'
        }, status=status.HTTP_200_OK)
    except Exception as e:
        return Response({
            'status': False,
            'message': f'Gagal menghapus data bank: {str(e)}'
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
