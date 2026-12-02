"""Explicit, one-frame Windows screen/window capture for local vision requests."""
import base64
import io
import os


def capture_frame(selection: str, handle: int | None = None) -> dict:
    if os.name != 'nt':
        raise RuntimeError('Screen capture is available on Windows only')
    from PIL import ImageGrab
    if selection == 'screen':
        image = ImageGrab.grab(all_screens=False)
        target = 'primary screen'
    elif selection == 'window' and handle:
        import win32gui
        if not win32gui.IsWindow(handle) or not win32gui.IsWindowVisible(handle) or win32gui.IsIconic(handle):
            raise ValueError('Selected window is no longer visible')
        title = win32gui.GetWindowText(handle)
        if not title:
            raise ValueError('Selected window has no title')
        box = win32gui.GetWindowRect(handle)
        if box[2] <= box[0] or box[3] <= box[1]:
            raise ValueError('Selected window has no visible area')
        image = ImageGrab.grab(bbox=box, all_screens=True)
        target = title
    else:
        raise ValueError('Select the primary screen or a visible window')
    image.thumbnail((1600, 1200))
    stream = io.BytesIO()
    image.save(stream, format='PNG', optimize=True)
    raw = stream.getvalue()
    if len(raw) > 6_000_000:
        raise ValueError('Captured image exceeds the 6 MB vision limit')
    return {'image': base64.b64encode(raw).decode('ascii'), 'target': target,
            'width': image.width, 'height': image.height, 'bytes': len(raw),
            'saved': False, 'continuous': False}
