/** @odoo-module **/

import {ListController} from "@web/views/list/list_controller";
import {patch} from '@web/core/utils/patch';
import {useService} from "@web/core/utils/hooks";
patch(ListController.prototype, {
    async setup() {
        super.setup()
        this.orm = useService("orm");
        this.rpc = useService('rpc');
        this.props.is_display = await this.get_is_display()

    },
    async get_is_display() {
        const display = await this.orm.call(
            'export.import.template',
            'import_button',
            [[]],
            {
                model_name:this.props.resModel
            }
        )
        return display
    },

    _importAction() {
        this.actionService.doAction({
            "type": 'ir.actions.act_window',
            "res_model": 'import.export.wizard',
            "views": [[false, 'form']],
            "target": 'new',
            "context": {
                "default_model_name": this.props.resModel
            }
        });
    }

})