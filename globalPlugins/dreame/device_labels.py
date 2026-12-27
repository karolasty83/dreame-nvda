"""Device availability reported by the cloud, separate from login state."""


def device_label(device):
    online = device.get('online')
    availability = ('online' if online else 'offline') if type(online) is bool else 'dostępność nieznana'
    return f"{device['name']} ({device['model']}) — {availability}"
