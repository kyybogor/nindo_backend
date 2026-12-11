import datetime
import random
import string
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework import status
from django.db import connection


def generate_key_short(prefix='PRO'):
    now = datetime.datetime.now()
    rand_str = ''.join(random.choices(string.ascii_uppercase + string.digits, k=4))
    return f"{prefix}{now.month}{now.year}{rand_str}"


@api_view(['GET'])
def get_master_produk(request):
    """
    Mengambil daftar produk (JOIN tb_kategori) dan daftar kategori untuk dropdown
    """
    try:
        with connection.cursor() as cursor:
            # Query produk (native: select a.*,b.nm_kategori from tb_product a join tb_kategori b on a.brand=b.id_kategori order by a.id_product desc)
            cursor.execute("""
                SELECT a.id_product, a.nm_product, a.gambar, a.qty, a.minim, a.maxim, 
                       a.price, a.brand, a.id_cabang, a.bundling, b.nm_kategori 
                FROM tb_product a 
                JOIN tb_kategori b ON a.brand = b.id_kategori 
                ORDER BY a.id_product DESC
            """)
            columns = [col[0] for col in cursor.description]
            products = [dict(zip(columns, row)) for row in cursor.fetchall()]

            # Query kategori (native: select * from tb_kategori order by nm_kategori desc)
            cursor.execute("SELECT id_kategori, nm_kategori FROM tb_kategori ORDER BY nm_kategori DESC")
            cat_columns = [col[0] for col in cursor.description]
            categories = [dict(zip(cat_columns, row)) for row in cursor.fetchall()]

        return Response({
            'status': True,
            'data': products,
            'kategori': categories
        }, status=status.HTTP_200_OK)
    except Exception as e:
        return Response({
            'status': False,
            'message': f'Gagal mengambil data produk: {str(e)}'
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['POST'])
def save_master_produk(request):
    """
    Tambah baru (Insert) atau Edit (Update) data master produk
    Sesuai aksi save pada barang.php
    """
    try:
        data = request.data
        id_product = data.get('id_product', '').strip()
        nm_product = data.get('nm_product', '').strip()
        minim = data.get('minim', 0)
        maxim = data.get('maxim', 0)
        price = data.get('price', 0)
        brand = data.get('brand', '').strip() # id_kategori
        bundling = data.get('bundling', '').strip()
        gambar = data.get('gambar', '').strip() or 'img/product/default.png'

        if not nm_product:
            return Response({
                'status': False,
                'message': 'Nama produk wajib diisi.'
            }, status=status.HTTP_400_BAD_REQUEST)

        with connection.cursor() as cursor:
            if not id_product:
                # INSERT (Simpan Baru)
                new_id = generate_key_short('PRO')
                cursor.execute("""
                    INSERT INTO tb_product(id_product, nm_product, gambar, qty, minim, maxim, price, brand, id_cabang, bundling)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """, [new_id, nm_product, gambar, 0, minim, maxim, price, brand, 'pusat', bundling])

                return Response({
                    'status': True,
                    'message': 'Save Data Success',
                    'id_product': new_id
                }, status=status.HTTP_200_OK)
            else:
                # UPDATE (Edit Data)
                if gambar and gambar != 'img/product/default.png':
                    cursor.execute("""
                        UPDATE tb_product 
                        SET bundling=%s, nm_product=%s, gambar=%s, minim=%s, maxim=%s, price=%s, brand=%s 
                        WHERE id_product=%s
                    """, [bundling, nm_product, gambar, minim, maxim, price, brand, id_product])
                else:
                    cursor.execute("""
                        UPDATE tb_product 
                        SET bundling=%s, nm_product=%s, minim=%s, maxim=%s, price=%s, brand=%s 
                        WHERE id_product=%s
                    """, [bundling, nm_product, minim, maxim, price, brand, id_product])

                return Response({
                    'status': True,
                    'message': 'Save Data Success',
                    'id_product': id_product
                }, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({
            'status': False,
            'message': f'ERROR : Save Data Failed ({str(e)})'
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['POST'])
def delete_master_produk(request):
    """
    Hapus produk berdasarkan id_hapus / id_product
    Sesuai aksi delete pada barang.php (Mencegah hapus jika ada penjualan aktif)
    """
    try:
        data = request.data
        id_hapus = data.get('id_hapus') or data.get('id_product')

        if not id_hapus:
            return Response({
                'status': False,
                'message': 'ID produk yang akan dihapus tidak boleh kosong.'
            }, status=status.HTTP_400_BAD_REQUEST)

        with connection.cursor() as cursor:
            # Cek apakah barang pernah dijual pada SO (so2 & so1) status != 4
            cursor.execute("""
                SELECT s.id_so2 
                FROM so2 s 
                JOIN so1 p ON s.id_so1 = p.id_so1 
                WHERE p.status <> 4 AND s.id_bahan = %s
            """, [id_hapus])
            
            rows = cursor.fetchall()
            if len(rows) > 0:
                return Response({
                    'status': False,
                    'message': 'Data tidak bisa dihapus karna masih ada penjualan'
                }, status=status.HTTP_400_BAD_REQUEST)

            # Lakukan penghapusan data
            cursor.execute("DELETE FROM tb_product WHERE id_product = %s", [id_hapus])
            cursor.execute("DELETE FROM tb_product_modal WHERE id_product = %s", [id_hapus])

        return Response({
            'status': True,
            'message': 'Delete Data Success'
        }, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({
            'status': False,
            'message': f'ERROR : Delete Data Failed ({str(e)})'
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
