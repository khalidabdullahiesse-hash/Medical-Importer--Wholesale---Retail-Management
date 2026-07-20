import base64

from odoo.tools import file_open


def post_init_hook(env):
    """Apply the Meducial brand and replace the generated starter navigation."""
    website = env["website"].search([], limit=1)
    if not website:
        return

    company = website.company_id
    logo = file_open("medical_website/static/src/img/meducial-logo.svg", "rb").read()
    company.write({
        "name": "Meducial",
        "logo": base64.b64encode(logo),
    })
    website.write({
        "name": "Meducial",
        "homepage_url": "/",
    })

    root_menu = website.menu_id
    root_menu.child_id.unlink()
    menu_values = [
        ("Home", "/", 10),
        ("Solutions", "/#solutions", 20),
        ("Portfolio", "/#portfolio", 30),
        ("Quality", "/#quality", 40),
        ("About", "/#about", 50),
        ("Contact", "/contactus", 60),
    ]
    env["website.menu"].create([
        {
            "name": name,
            "url": url,
            "sequence": sequence,
            "parent_id": root_menu.id,
            "website_id": website.id,
        }
        for name, url, sequence in menu_values
    ])

