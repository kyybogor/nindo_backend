from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework import status
from django.db import connection, transaction

@api_view(['GET'])
def get_stock_report_list(request):
    """
    Mengambil daftar Laporan Stok Produk (Stock Available = Masuk - Keluar)
    Referensi: stock_report2.php
    """
    try:
        search_val = request.GET.get('search', '').strip()

        with connection.cursor() as cursor:
            # 1. Query Produk
            if search_val:
                cursor.execute("""
                    SELECT id_product, nm_product, qty 
                    FROM tb_product 
                    WHERE id_product <> '' AND (id_product LIKE %s OR nm_product LIKE %s)
                    ORDER BY id_product ASC
                """, [f"%{search_val}%", f"%{search_val}%"])
            else:
                cursor.execute("""
                    SELECT id_product, nm_product, qty 
                    FROM tb_product 
                    WHERE id_product <> ''
                    ORDER BY id_product ASC
                """)
            products = cursor.fetchall()

            # 2. Query total barang masuk (po2 join po1) where po1.status <> 4
            cursor.execute("""
                SELECT p.id_bahan, SUM(p.qty) as total_masuk 
                FROM po2 p 
                JOIN po1 p1 ON p.id_po1 = p1.id_po1 
                WHERE p1.status <> 4 
                GROUP BY p.id_bahan
            """)
            masuk_rows = cursor.fetchall()
            masuk_map = {row[0]: float(row[1] or 0) for row in masuk_rows}

            # 3. Query total barang keluar (so2 join so1) where so1.status <> 4
            cursor.execute("""
                SELECT p.id_bahan, SUM(p.qty) as total_keluar 
                FROM so2 p 
                JOIN so1 s1 ON p.id_so1 = s1.id_so1 
                WHERE s1.status <> 4 
                GROUP BY p.id_bahan
            """)
            keluar_rows = cursor.fetchall()
            keluar_map = {row[0]: float(row[1] or 0) for row in keluar_rows}

            # 4. Gabungkan data
            result_list = []
            for prod in products:
                id_product, nm_product, qty_db = prod[0], prod[1], float(prod[2] or 0)
                masuk = masuk_map.get(id_product, 0.0)
                keluar = keluar_map.get(id_product, 0.0)
                stock_available = masuk - keluar

                result_list.append({
                    'id_product': id_product,
                    'nm_product': nm_product or '',
                    'qty_db': qty_db,
                    'masuk': masuk,
                    'keluar': keluar,
                    'stock_available': stock_available
                })

        return Response({
            'status': True,
            'data': result_list
        }, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({
            'status': False,
            'message': f'Gagal mengambil data stock report: {str(e)}'
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['GET'])
def get_stock_report_detail(request):
    """
    Mengambil riwayat transaksi Masuk (PO) & Keluar (SO) untuk 1 produk spesifik.
    Referensi: stock_report2.php (detail query)
    """
    try:
        id_product = request.GET.get('id_product', '').strip()
        if not id_product:
            return Response({
                'status': False,
                'message': 'Parameter id_product wajib diisi'
            }, status=status.HTTP_400_BAD_REQUEST)

        history = []
        with connection.cursor() as cursor:
            # Query PO (Barang Masuk)
            cursor.execute("""
                SELECT p.qty, 'Masuk' as sts, p1.id_po1 as id_trans, p1.tgl_po as tgl
                FROM po2 p 
                JOIN po1 p1 ON p.id_po1 = p1.id_po1 
                WHERE p1.status <> 4 AND p.id_bahan = %s
                ORDER BY p1.tgl_po ASC
            """, [id_product])
            for row in cursor.fetchall():
                history.append({
                    'id_transaksi': row[2],
                    'tgl': str(row[3]) if row[3] else '',
                    'jenis': 'Masuk',
                    'qty_masuk': float(row[0] or 0),
                    'qty_keluar': 0.0
                })

            # Query SO (Barang Keluar)
            cursor.execute("""
                SELECT s.qty, 'Keluar' as sts, s1.id_so1 as id_trans, s1.tgl_so as tgl
                FROM so2 s 
                JOIN so1 s1 ON s.id_so1 = s1.id_so1 
                WHERE s1.status <> 4 AND s.id_bahan = %s
                ORDER BY s1.tgl_so ASC
            """, [id_product])
            for row in cursor.fetchall():
                history.append({
                    'id_transaksi': row[2],
                    'tgl': str(row[3]) if row[3] else '',
                    'jenis': 'Keluar',
                    'qty_masuk': 0.0,
                    'qty_keluar': float(row[0] or 0)
                })

        # Sort history by date ASC
        history.sort(key=lambda x: x['tgl'])

        return Response({
            'status': True,
            'id_product': id_product,
            'history': history
        }, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({
            'status': False,
            'message': f'Gagal mengambil detail riwayat stok: {str(e)}'
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['POST'])
def sync_stock_qty(request):
    """
    Hitung ulang & simpan ulang total stok (Masuk - Keluar) ke tb_product.qty
    Referensi: stock_report2.php (isset($_POST['saveqty']))
    """
    try:
        updated_count = 0
        with transaction.atomic():
            with connection.cursor() as cursor:
                # Query produk
                cursor.execute("SELECT id_product FROM tb_product WHERE id_product <> ''")
                products = [row[0] for row in cursor.fetchall()]

                for id_prod in products:
                    # Sum Masuk
                    cursor.execute("""
                        SELECT SUM(p.qty) FROM po2 p 
                        JOIN po1 p1 ON p.id_po1 = p1.id_po1 
                        WHERE p1.status <> 4 AND p.id_bahan = %s
                    """, [id_prod])
                    row_m = cursor.fetchone()
                    masuk = float(row_m[0] or 0) if row_m else 0.0

                    # Sum Keluar
                    cursor.execute("""
                        SELECT SUM(p.qty) FROM so2 p 
                        JOIN so1 s1 ON p.id_so1 = s1.id_so1 
                        WHERE s1.status <> 4 AND p.id_bahan = %s
                    """, [id_prod])
                    row_k = cursor.fetchone()
                    keluar = float(row_k[0] or 0) if row_k else 0.0

                    ttl = masuk - keluar

                    # Update DB
                    cursor.execute("UPDATE tb_product SET qty = %s WHERE id_product = %s", [ttl, id_prod])
                    updated_count += 1

        return Response({
            'status': True,
            'message': f'Berhasil melakukan sinking stok {updated_count} produk',
            'updated_count': updated_count
        }, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({
            'status': False,
            'message': f'Gagal sync stok: {str(e)}'
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
