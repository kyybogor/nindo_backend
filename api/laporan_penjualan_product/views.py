from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework import status
from django.db import connection

@api_view(['GET'])
def get_laporan_penjualan_product(request):
    """
    Mengambil Laporan Penjualan Product (tb_product + so2 + so1)
    Referensi: product_report.php
    Card per Produk memuat: nama produk, qty, price, dan total.
    Mendukung filter: tgl1, tgl2, bln, th, search
    """
    try:
        tgl1 = request.GET.get('tgl1', '').strip()
        tgl2 = request.GET.get('tgl2', '').strip()
        bln = request.GET.get('bln', '').strip()
        th = request.GET.get('th', '').strip()
        search_val = request.GET.get('search', '').strip()

        so1_where = ["s1.status <> '4'"]
        so1_params = []

        if tgl1:
            so1_where.append("s1.tgl_so >= %s")
            so1_params.append(tgl1)
        if tgl2:
            so1_where.append("s1.tgl_so <= %s")
            so1_params.append(tgl2)

        if bln:
            so1_where.append("s1.tgl_so LIKE %s")
            so1_params.append(f"%-{bln.zfill(2)}-%")
        if th:
            so1_where.append("s1.tgl_so LIKE %s")
            so1_params.append(f"{th}-%")

        so1_where_sql = " AND ".join(so1_where)

        prod_where = []
        prod_params = []
        if search_val:
            prod_where.append("(p.nm_product LIKE %s OR p.id_product LIKE %s)")
            prod_params.extend([f"%{search_val}%", f"%{search_val}%"])

        prod_where_sql = " WHERE " + " AND ".join(prod_where) if prod_where else ""

        query = f"""
            SELECT p.id_product, p.nm_product, 
                   COALESCE(SUM(s2.qty), 0) as total_qty, 
                   COALESCE(MAX(s2.harga), 0) as price, 
                   COALESCE(SUM(s2.qty * s2.harga), 0) as total_penjualan
            FROM tb_product p
            LEFT JOIN so2 s2 ON s2.id_bahan = p.id_product
            LEFT JOIN so1 s1 ON s1.id_so1 = s2.id_so1 AND {so1_where_sql}
            {prod_where_sql}
            GROUP BY p.id_product, p.nm_product
            HAVING total_qty > 0
            ORDER BY total_penjualan DESC, total_qty DESC
        """

        full_params = so1_params + prod_params

        with connection.cursor() as cursor:
            cursor.execute(query, full_params)
            rows = cursor.fetchall()

            result_list = []
            grand_total_qty = 0.0
            grand_total = 0.0

            for row in rows:
                id_prod = row[0] or ''
                nm_prod = row[1] or 'Produk'
                qty = float(row[2] or 0)
                price = float(row[3] or 0)
                total = float(row[4] or 0)

                grand_total_qty += qty
                grand_total += total

                result_list.append({
                    'id_product': id_prod,
                    'nm_product': nm_prod,
                    'qty': qty,
                    'price': price,
                    'harga': price,
                    'total': total
                })

        return Response({
            'status': True,
            'grand_total_qty': grand_total_qty,
            'grand_total': grand_total,
            'total_count': len(result_list),
            'data': result_list
        }, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({
            'status': False,
            'message': f'Gagal mengambil laporan penjualan produk: {str(e)}'
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
