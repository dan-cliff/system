# Odoo's own icon for the Point of Sale menu we restyle in data/menu_icons.xml.
_POS_MENU_ICON = 'point_of_sale,static/description/icon.png'


def uninstall_hook(env):
    """Give the Point of Sale menu Odoo's icon back."""
    menu = env.ref('point_of_sale.menu_point_root', raise_if_not_found=False)
    if menu:
        menu.web_icon = _POS_MENU_ICON
