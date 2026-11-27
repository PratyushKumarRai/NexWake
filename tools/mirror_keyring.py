import keyring

targets = [
    ('RemotePC_Broker', 'laptop'),
    ('RemotePC_Broker', 'pcagent'),
    ('RemotePC_RustDesk', 'default'),
    ('RemotePC_Pairing', 'pairing_key'),
    ('RemotePC_Laptop_default', 'rustdesk_password'),
    ('RemotePC_RustDesk', 'laptop')
]

for s, u in targets:
    try:
        val = keyring.get_password(s, u)
        if val:
            print(f"Found {s} / {u}")
            new_s = s.replace('RemotePC_', 'NexWake_')
            keyring.set_password(new_s, u, val)
            print(f"  -> Mirrored to {new_s} / {u}")
        else:
            print(f"No entry for {s} / {u}")
    except Exception as e:
        print(f"Error {s} / {u}: {e}")
