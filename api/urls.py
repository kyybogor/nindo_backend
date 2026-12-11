from django.urls import path, include

urlpatterns = [
    path('login/', include('api.login.urls')),
    path('bank/', include('api.bank.urls')),
    path('master-produk/', include('api.master_produk.urls')),
    path('master-customer-supplier/', include('api.master_customer_supplier.urls')),
    path('master-bank/', include('api.master_bank.urls')),
    path('barang-masuk/', include('api.barang_masuk.urls')),
    path('barang-keluar/', include('api.barang_keluar.urls')),
    path('harga-modal/', include('api.harga_modal.urls')),
    path('stock-report/', include('api.stock_report.urls')),
    path('laporan-barang-masuk/', include('api.laporan_barang_masuk.urls')),
    path('laporan-barang-keluar/', include('api.laporan_barang_keluar.urls')),
    path('laporan-jatuh-tempo/', include('api.laporan_jatuh_tempo.urls')),
    path('laporan-piutang-customer/', include('api.laporan_piutang_customer.urls')),
    path('laporan-penjualan-product/', include('api.laporan_penjualan_product.urls')),
    path('laporan-jual-modal/', include('api.laporan_jual_modal.urls')),
    path('dashboard/', include('api.dashboard.urls')),
]