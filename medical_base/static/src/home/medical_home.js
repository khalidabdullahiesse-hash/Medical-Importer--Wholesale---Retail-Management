/** @odoo-module **/

import { Component, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

const HOME_MENU_XMLID = "medical_base.menu_medical_home";
const DEFAULT_ICON = "/web/static/img/default_icon_app.png";

export class MedicalHome extends Component {
    static template = "medical_base.MedicalHome";
    static props = { "*": true };

    setup() {
        this.menuService = useService("menu");
        this.state = useState({ query: "" });
    }

    get apps() {
        const query = this.state.query.trim().toLocaleLowerCase();
        return this.menuService
            .getApps()
            .filter((app) => app.xmlid !== HOME_MENU_XMLID)
            .filter((app) => !query || app.name.toLocaleLowerCase().includes(query));
    }

    getAppIcon(app) {
        return app.webIconData || DEFAULT_ICON;
    }

    getAppHref(app) {
        return `/odoo/${app.actionPath || `action-${app.actionID}`}`;
    }

    openApp(app) {
        return this.menuService.selectMenu(app);
    }
}

registry.category("actions").add("medical_home", MedicalHome);
