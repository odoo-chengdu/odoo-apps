/** @odoo-module **/

import {useService} from "@web/core/utils/hooks";
import {Component, onWillUpdateProps, onWillStart, signal, onMounted, onWillUnmount, useProps, proxy, useEffect} from "@odoo/owl";
import {useDebounced} from "@web/core/utils/timing";
import {browser} from "@web/core/browser/browser";
import {SIZES} from "@web/core/ui/ui_utils";  // Odoo 20: SIZES moved from ui_service

import {ApprovalStatusLogs} from './approval_status_log';
import {ApprovalStatusLayers} from './approval_status_layer';


export class ApprovalStatus extends Component {
    props = useProps();  // Owl 3: props are exposed only through useProps
    setup() {
        super.setup();
        this.rootRef = signal.ref('root')
        this.orm = useService("orm");
        this.uiService = useService("ui");
        this.initInstanceId = this.props.initInstanceId;

        this.state = proxy({
            tabIndex: 0,
            expand: false,

            approvalState: {},
            layers: [],
            logs: []
        })

        this.updatedLoadStatus = useDebounced(this._loadApprovalStatus, 1000)
        this.onResize = useDebounced(this.onResize, 200)
        onWillStart(async () => await this._loadApprovalStatus());
        onMounted(() => {
            this.onResize();
            browser.addEventListener("resize", this.onResize)
        });
        onWillUpdateProps(async (nextProps) => {
            this.initInstanceId = nextProps.initInstanceId;
            await this.updatedLoadStatus()
        });
        onWillUnmount(() => {
            browser.removeEventListener("resize", this.onResize);
            document.body.classList.remove("o_approval_panel_present", "o_approval_panel_open");
        });
        // 给右侧消息区留出位置：面板收起时让开竖向按钮，展开时让开整个面板
        useEffect(() => {
            document.body.classList.add("o_approval_panel_present");
            document.body.classList.toggle("o_approval_panel_open", !!this.state.expand);
        });
    }

    toggleExpand() {
        this.state.expand = !this.state.expand;
        this.onResize();
    }

    async _loadApprovalStatus() {
        const {
            approvalState,
            layers,
            logs
        } = await this.orm.call('web.approval.instance', 'load_approval_status', [this.initInstanceId]);
        Object.assign(this.state, {
            approvalState, layers, logs
        })
    }

    async instanceChanged(ev) {
        this.initInstanceId = parseInt(ev.currentTarget.value)
        await this._loadApprovalStatus()
    }

    onResize() {
        const chatterEl = document.querySelector('.o_FormRenderer_chatterContainer');

        const el = this.rootRef();
        const height = browser.innerHeight;
        const navbarHeight = parseFloat(document.defaultView.getComputedStyle(document.querySelector('.o_main_navbar')).height)
        const controlHeight = parseFloat(document.defaultView.getComputedStyle(document.querySelector('.o_control_panel')).height)
        let elHeight = height - navbarHeight;
        if (this.uiService.size < SIZES.XXL || !chatterEl) {
            elHeight -= controlHeight
        }
        el.style.height = `${elHeight}px`
    }
}

ApprovalStatus.template = 'web_approval.ApprovalStatus';
ApprovalStatus.components = {ApprovalStatusLogs, ApprovalStatusLayers}

