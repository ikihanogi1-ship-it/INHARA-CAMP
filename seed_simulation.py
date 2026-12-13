from app import init_db, seed_simulation_data


if __name__ == "__main__":
    init_db(seed_simulation=False)
    if seed_simulation_data():
        print("Data simulasi multi-periode berhasil dibuat.")
    else:
        print("Data transaksi sudah ada; database tidak diubah.")
