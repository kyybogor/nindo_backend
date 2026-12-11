import datetime
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework import status
from django.db import connection, transaction

@api_view(['GET'])
def get_harga_modal_list(request):
    """
    Mengambil daftar produk dan harga modal berdasarkan bulan (bln) dan tahun (th).
    Referensi: hrg_modal.php
    """
    try:
        now = datetime.datetime.now()
        bln = request.GET.get('bln', '').strip()
        th = request.GET.get('th', '').strip()

        if not bln:
            bln = str(now.month)
        if not th:
            th = str(now.year)

        try:
            bln_int = int(bln)
            bln_str = str(bln_int)
        except ValueError:
            bln_str = bln

        with connection.cursor() as cursor:
            # Query produk (native: SELECT a.*, b.nm_kategori FROM tb_product a JOIN tb_kategori b ON a.brand=b.id_kategori ORDER BY a.id_product DESC)
            cursor.execute("""
                SELECT a.id_product, a.nm_product, a.bundling, b.nm_kategori 
                FROM tb_product a 
                LEFT JOIN tb_kategori b ON a.brand = b.id_kategori 
                ORDER BY a.id_product DESC
            """)
            columns = [col[0] for col in cursor.description]
            products = [dict(zip(columns, row)) for row in cursor.fetchall()]

            # Query hr_modal untuk bulan dan tahun terkait
            cursor.execute("""
                SELECT id_product, hrg 
                FROM tb_product_modal 
                WHERE (bln = %s OR bln = %s) AND th = %s
            """, [bln_str, str(bln_str).zfill(2), th])
            
            modal_rows = cursor.fetchall()
            modal_map = {row[0]: row[1] for row in modal_rows}

            result_list = []
            for prod in products:
                prod_id = prod['id_product']
                if prod_id in modal_map:
                    hrg = modal_map[prod_id]
                    is_new = False
                else:
                    hrg = ''
                    is_new = True

                result_list.append({
                    'id_product': prod_id,
                    'nm_product': prod['nm_product'] or '',
                    'bundling': prod['bundling'] or '',
                    'nm_kategori': prod['nm_kategori'] or '',
                    'hrg': str(hrg) if hrg is not None else '',
                    'is_new': is_new,
                })

        return Response({
            'status': True,
            'bln': bln_str,
            'th': th,
            'data': result_list
        }, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({
            'status': False,
            'message': f'Gagal mengambil data harga modal: {str(e)}'
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['POST'])
def save_harga_modal(request):
    """
    Menyimpan / Mengupdate harga modal produk untuk bulan & tahun tertentu.
    Referensi: hrg_modal.php (isset($_POST['edit']))
    """
    try:
        data = request.data
        bln = str(data.get('bln', '')).strip()
        th = str(data.get('th', '')).strip()
        items = data.get('items', [])

        if not bln or not th:
            return Response({
                'status': False,
                'message': 'Bulan dan Tahun wajib diisi'
            }, status=status.HTTP_400_BAD_REQUEST)

        try:
            bln_str = str(int(bln))
        except ValueError:
            bln_str = bln

        with transaction.atomic():
            with connection.cursor() as cursor:
                for item in items:
                    id_product = item.get('id_product')
                    hrg = str(item.get('hrg', '')).strip()

                    if not id_product:
                        continue

                    # Check exist di DB untuk bulan & tahun tsb
                    cursor.execute("""
                        SELECT COUNT(*) FROM tb_product_modal 
                        WHERE id_product = %s AND (bln = %s OR bln = %s) AND th = %s
                    """, [id_product, bln_str, str(bln_str).zfill(2), th])
                    exists = cursor.fetchone()[0] > 0

                    if not exists:
                        cursor.execute("""
                            INSERT INTO tb_product_modal (id_product, hrg, bln, th)
                            VALUES (%s, %s, %s, %s)
                        """, [id_product, hrg, bln_str, th])
                    else:
                        cursor.execute("""
                            UPDATE tb_product_modal 
                            SET hrg = %s 
                            WHERE id_product = %s AND (bln = %s OR bln = %s) AND th = %s
                        """, [hrg, id_product, bln_str, str(bln_str).zfill(2), th])

        return Response({
            'status': True,
            'message': 'Data harga modal berhasil disimpan'
        }, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({
            'status': False,
            'message': f'Gagal menyimpan data harga modal: {str(e)}'
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['POST'])
def copy_harga_modal(request):
    """
    Menyalin harga modal dari bulan sebelumnya (bulan - 1).
    Referensi: hrg_modal.php (isset($_POST['copy']))
    """
    try:
        data = request.data
        bln = str(data.get('bln', '')).strip()
        th = str(data.get('th', '')).strip()

        if not bln or not th:
            return Response({
                'status': False,
                'message': 'Bulan dan Tahun target wajib diisi'
            }, status=status.HTTP_400_BAD_REQUEST)

        bln_int = int(bln)
        th_int = int(th)

        if bln_int == 1:
            prev_bln = 12
            prev_th = th_int - 1
        else:
            prev_bln = bln_int - 1
            prev_th = th_int

        prev_bln_str = str(prev_bln)
        prev_th_str = str(prev_th)
        target_bln_str = str(bln_int)
        target_th_str = str(th_int)

        copied_count = 0
        with transaction.atomic():
            with connection.cursor() as cursor:
                # Select data dari bulan sebelumnya
                cursor.execute("""
                    SELECT id_product, hrg FROM tb_product_modal 
                    WHERE (bln = %s OR bln = %s) AND th = %s
                """, [prev_bln_str, str(prev_bln_str).zfill(2), prev_th_str])
                rows = cursor.fetchall()

                for id_product, hrg in rows:
                    # Check exist di target
                    cursor.execute("""
                        SELECT COUNT(*) FROM tb_product_modal 
                        WHERE id_product = %s AND (bln = %s OR bln = %s) AND th = %s
                    """, [id_product, target_bln_str, str(target_bln_str).zfill(2), target_th_str])
                    exists = cursor.fetchone()[0] > 0

                    if exists:
                        cursor.execute("""
                            UPDATE tb_product_modal 
                            SET hrg = %s 
                            WHERE id_product = %s AND (bln = %s OR bln = %s) AND th = %s
                        """, [hrg, id_product, target_bln_str, str(target_bln_str).zfill(2), target_th_str])
                    else:
                        cursor.execute("""
                            INSERT INTO tb_product_modal (id_product, hrg, bln, th)
                            VALUES (%s, %s, %s, %s)
                        """, [id_product, hrg, target_bln_str, target_th_str])
                    copied_count += 1

        return Response({
            'status': True,
            'message': f'Berhasil menyalin {copied_count} data harga modal dari bulan sebelumnya',
            'copied_count': copied_count
        }, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({
            'status': False,
            'message': f'Gagal menyalin harga modal: {str(e)}'
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
