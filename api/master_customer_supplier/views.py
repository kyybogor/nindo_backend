import datetime
import re
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework import status
from django.db import connection


def generate_idsupp():
    """
    Generate auto key id_supp (SUP000001, SUP000002, ...)
    Sesuai fungsi generate_idsupp() pada lib/appcode.php
    """
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT MAX(id_supp) FROM tb_supp WHERE id_supp LIKE 'SUP%'")
            row = cursor.fetchone()
            if row and row[0]:
                max_id = str(row[0])
                numeric_part = re.sub(r'[^0-9]', '', max_id[3:]) if len(max_id) > 3 else '0'
                next_num = int(numeric_part) + 1 if numeric_part.isdigit() else 1
                return f"SUP{str(next_num).zfill(6)}"
            else:
                return "SUP000001"
    except Exception:
        return f"SUP{datetime.datetime.now().strftime('%Y%m%d%H%M%S')}"


@api_view(['GET'])
def get_master_customer_supplier(request):
    """
    Mengambil daftar customer & supplier
    Query native: select * from tb_supp where nm_supp <> 'Terhapus' order by jenis desc, nm_supp asc
    """
    try:
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT id_supp, nm_supp, hp, email, alamat, dibuat_tgl, diubah_tgl, jenis 
                FROM tb_supp 
                WHERE nm_supp <> 'Terhapus' 
                ORDER BY jenis DESC, nm_supp ASC
            """)
            columns = [col[0] for col in cursor.description]
            data = [dict(zip(columns, row)) for row in cursor.fetchall()]

            for item in data:
                if isinstance(item.get('dibuat_tgl'), (datetime.date, datetime.datetime)):
                    item['dibuat_tgl'] = item['dibuat_tgl'].strftime('%Y-%m-%d')
                if isinstance(item.get('diubah_tgl'), (datetime.date, datetime.datetime)):
                    item['diubah_tgl'] = item['diubah_tgl'].strftime('%Y-%m-%d')

        return Response({
            'status': True,
            'data': data
        }, status=status.HTTP_200_OK)
    except Exception as e:
        return Response({
            'status': False,
            'message': f'Gagal mengambil data customer & supplier: {str(e)}'
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['POST'])
def save_master_customer_supplier(request):
    """
    Simpan data baru (Insert) atau Edit (Update) data Customer & Supplier
    Sesuai logika PHP native supplier.php:
    - Jika id_supp kosong & jenis == 'Customer': id_supp = hp
    - Jika id_supp kosong & jenis != 'Customer': id_supp = generate_idsupp()
    - Jika id_supp ada: Update tb_supp
    """
    try:
        data = request.data
        id_supp = data.get('id_supp', '').strip()
        nm_supp = data.get('nm_supp', '').strip()
        hp = data.get('hp', '').strip()
        email = data.get('email', '').strip()
        alamat = data.get('alamat', '').strip()
        jenis = data.get('jenis', '').strip() or 'Supplier'
        today = datetime.date.today().strftime('%Y-%m-%d')

        if not nm_supp:
            return Response({
                'status': False,
                'message': 'Nama Supplier / Customer wajib diisi.'
            }, status=status.HTTP_400_BAD_REQUEST)

        with connection.cursor() as cursor:
            if not id_supp:
                # INSERT BARU
                if jenis == 'Customer':
                    new_id = hp if hp else generate_idsupp()
                else:
                    new_id = generate_idsupp()

                cursor.execute("""
                    INSERT INTO tb_supp(id_supp, nm_supp, hp, email, alamat, dibuat_tgl, jenis)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                """, [new_id, nm_supp, hp, email, alamat, today, jenis])

                return Response({
                    'status': True,
                    'message': 'Save Data Success',
                    'id_supp': new_id
                }, status=status.HTTP_200_OK)
            else:
                # UPDATE DATA EXISTING
                cursor.execute("""
                    UPDATE tb_supp 
                    SET nm_supp=%s, hp=%s, email=%s, alamat=%s, diubah_tgl=%s, jenis=%s 
                    WHERE id_supp=%s
                """, [nm_supp, hp, email, alamat, today, jenis, id_supp])

                return Response({
                    'status': True,
                    'message': 'Save Data Success',
                    'id_supp': id_supp
                }, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({
            'status': False,
            'message': f'Gagal menyimpan data: {str(e)}'
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['POST'])
def delete_master_customer_supplier(request):
    """
    Hapus data Customer / Supplier
    Sesuai logika PHP native: DELETE FROM tb_supp WHERE id_supp='...'
    """
    try:
        data = request.data
        id_hapus = data.get('id_hapus', '').strip() or data.get('id_supp', '').strip()

        if not id_hapus:
            return Response({
                'status': False,
                'message': 'ID Supplier / Customer wajib diisi untuk menghapus.'
            }, status=status.HTTP_400_BAD_REQUEST)

        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM tb_supp WHERE id_supp=%s", [id_hapus])

        return Response({
            'status': True,
            'message': 'Delete Data Success'
        }, status=status.HTTP_200_OK)
    except Exception as e:
        return Response({
            'status': False,
            'message': f'Gagal menghapus data: {str(e)}'
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
