"""Fundo borrado: a própria imagem, cobrindo a tela em volta do ponto de foco."""

SHRINK = 8  # borrar pequeno e ampliar dá o mesmo resultado e custa bem menos
SOFTNESS = 12  # o desvio do borrão é a menor medida da tela dividida por isto


def blurred_chain(size: tuple[int, int], focus_x: str, focus_y: str) -> str:
    """``focus_x`` e ``focus_y``: expressões do FFmpeg em milésimos da imagem. O recorte para
    nas bordas sozinho (o ``crop`` limita a posição)."""
    width, height = size
    small = [max(2, side // SHRINK // 2 * 2) for side in size]
    return (
        f"scale={small[0]}:{small[1]}:force_original_aspect_ratio=increase:out_range=tv,"
        f"crop={small[0]}:{small[1]}:x='iw*({focus_x})/1000-ow/2':y='ih*({focus_y})/1000-oh/2',"
        f"gblur=sigma={min(small) / SOFTNESS:.2f}:steps=2,"
        f"scale={width}:{height}:flags=bicubic,setsar=1"
    )
