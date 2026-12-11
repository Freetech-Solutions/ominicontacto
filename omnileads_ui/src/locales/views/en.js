export default {
    dashboard_home_page: {
        active_campaign_by_type: 'Active {type} Campaigns',
        agent_status: 'Agent Status',
        agent_status_oncall: 'On call',
        agent_status_pause: 'Pause',
        agent_status_ready: 'Ready',
        authenticated_agents: 'Authenticated Agents',
        califications: 'Dispositions',
        today: 'Today',
        yesterday: 'Yesterday',
        call_sumary: 'Call Sumary',
        call_sumary_attended: 'Attended',
        call_sumary_failed: 'Failed',
        configured_channels: 'Configured channels',
        voice_lines: 'Voice Lines',
        whatsapp_lines: 'WhatsApp Lines',
        meta_messenger_accounts: 'Meta Messenger Accounts',
        instagram_accounts: 'Instagram Accounts',
        email_accounts: 'Email Accounts'
    },
    add_agents_to_campaign: {
        already_agent_in_campaign: 'The agent is already in the campaign',
        already_agents_in_campaign: 'The following agents were already in the campaign: ( {agents} ), therefore not added',
        empty_campaign_notice: 'The campaign will run out of agents',
        how_to_edit_penalty: 'To modify the penalty select the column',
        agents_campaign: 'Campaign agents',
        agents_not_save: 'Agents not saved'
    },
    pause_sets: {
        title: 'Pause sets',
        configured_pauses: 'Configured pauses',
        infinite_pause: 'Infinite pause',
        pause_settings_will_be_deleted: 'All pause settings will be removed',
        pause_sets_not_deleted: 'Pause set not removed',
        pause_config_not_deleted: 'Pause setting not removed',
        pause_sets_without_pauses: 'Cannot create a pause set without pauses',
        how_to_edit_pause_setting: 'To edit the pauses, click on the Time cell to end pause'
    },
    pause_setting: {
        max_time_allowed: 'The maximum pause time is 8 hours (28800 seconds)',
        min_time_allowed: 'Infinite time, it means that you will never leave the pause (0 seconds)'
    },
    audit: {
        title: 'Administrative audit'
    },
    external_sites: {
        list_title: 'External Sites',
        show_hiddens: 'Show hidden',
        remove_hiddens: 'Remove hidden',
        hide: 'Hide',
        show: 'Unhide'
    },
    external_site_authentication: {
        test_auth: {
            label: 'Test Authentication'
        },
        list_title: 'External site authentications',
        edit_title: 'Edit external site authentication',
        new_title: 'New external site authentication'
    },
    call_dispositions: {
        list_title: 'Call Dispositions',
        edit_title: 'Edit Call Disposition',
        new_title: 'New Call Disposition',
        add_subcategory: 'Add New Subdisposition'
    },
    external_system: {
        new_agent_on_system: 'New agent in system',
        edit_agent_on_system: 'Edit agent in system'
    },
    form: {
        step1: {
            title: 'Form data'
        },
        step2: {
            title: 'Form fields'
        },
        step3: {
            title: 'Preview',
            display_name: 'Name:',
            display_description: 'Description:'
        }
    },
    outbound_route: {
        detail_title: 'Outbound route information',
        new_title: 'New Outbound route',
        edit_title: 'Edit Outbound route'
    },
    dial_pattern: {
        new_title: 'New dial pattern',
        edit_title: 'Edit dial pattern'
    },
    trunk: {
        new_title: 'New trunk',
        edit_title: 'Edit trunk'
    },
    group_of_hour: {
        new_title: 'New group of hour',
        edit_title: 'Edit group of hour'
    },
    time_validation: {
        new_title: 'New time validation',
        edit_title: 'Edit time validation'
    },
    ivr: {
        new_title: 'New IVR',
        edit_title: 'Edit IVR',
        configuration_time_out: 'Time Out Configuration',
        configuration_invalid_destination: 'Invalid destination Configuration',
        destinations: {
            time_out: 'Time out destination',
            invalid: 'Invalid destination'
        },
        audios: {
            types: {
                internal: 'Internal File',
                external: 'External File'
            },
            main: {
                title: 'Main audio',
                internal: 'Internal main audio',
                external: 'External main audio'
            },
            time_out: {
                title: 'Time out audio',
                internal: 'Internal time out audio',
                external: 'External time out audio'
            },
            invalid: {
                title: 'Invalid audio',
                internal: 'Internal invalid audio',
                external: 'External invalid audio'
            }
        }
    },
    destination_option: {
        new_title: 'New destination',
        edit_title: 'Edit destination'
    },
    register_server: {
        title: 'Instance record',
        info1: 'Thank you for using OMniLeads, the most complete and friendly Open Source Contact Center Suite on the market.',
        info2: 'Oops! This instance is not yet registered',
        info3: 'From this record, we can inform you about',
        info4: 'In addition, you can support us with use cases or software bugs in a more agile way (you can request to cancel the communication channel at any time',
        info5: 'In case of doubts, contact your Administrator',
        info6: 'New Releases',
        info7: 'New Addons',
        info8: 'Special offers',
        info9: 'Roadmap Trailers',
        info10: 'Blog Articles',
        info11: 'Product Notes',
        privacy_policies: 'Privacy policies',
        detail: {
            title: 'Thank you for your registration',
            already_register: 'Are you already registered',
            resend_key: 'Resend Key',
            user: 'User',
            http_responses: {
                res1: 'The key data was successfully sent to your email',
                res2: 'Failed to connect to the keyserver',
                res3: 'The data sent from the instance is not correct'
            }
        }
    },
    whatsapp: {
        message_template: {
            new_title: 'New message template',
            edit_title: 'Edit message template'
        },
        whatsapp_template: {
            new_title: 'New whatsapp template',
            edit_title: 'Edit whatsapp template'
        },
        provider: {
            new_title: 'New provider',
            edit_title: 'Edit the provider'
        },
        line: {
            new_title: 'create whatsapp line',
            edit_title: 'edit whatsapp line',
            tipos_de_destino: {
                campana: 'Campaign',
                interactivo: 'Interactive',
                flow: 'Flow'
            },
            flow: {
                title: 'Interactive menu Flow view',
                subtitle: 'This graphical editor works on the same blocks and options used by interactive mode.',
                open_builder: 'Open Flow',
                launch: 'Launch',
                add_block: 'Add block',
                edit_block: 'Edit block',
                main: 'Main',
                untitled_block: 'Untitled block',
                empty_body: 'No body configured',
                blocks: 'blocks',
                options_count: 'options',
                editor_help: 'Edit the selected block and its destinations.',
                empty_selection: 'Select a block to edit it.',
                option_label: 'Option',
                incoming_message: 'Incoming message',
                incoming_help: 'Conversation entry point. From here the flow goes to the main block.',
                no_options: 'No configured options',
                no_option_description: 'No description',
                more_options: 'more options',
                drag_help: 'Drag blocks to organize the tree and use Launch to edit each node.',
                cancel_link: 'Cancel link',
                connect: 'Connect',
                connections: 'Connections',
                click_target: 'Click the target block to connect the arrow.',
                connected_to: 'Connected to',
                unlinked: 'No destination',
                no_links: 'No configured links',
                open_emoji_picker: 'Open emoji picker',
                meta_rows_warning: 'Meta does not explicitly document whether row value and description support emojis. They are enabled for testing, but should be validated with your Meta provider.',
                preview_time: '09:27',
                default_list_button: 'Choose an option',
                fullscreen: 'Maximize',
                exit_fullscreen: 'Restore size'
            },
            step1: {
                title: 'Basic data'
            },
            step2: {
                title: 'Carrier data',
                sender: 'Sender',
                app_info: 'Info app'
            },
            step3: {
                title: 'Conection data',
                display_name: 'Name:',
                display_description: 'Description:',
                message: 'Messages',
                destination: 'Destination',
                time_group: 'Time group',
                empty_options: 'There must be at least one destination option'
            },
            option_form: {
                new_title: 'New option',
                edit_title: 'Edit option'
            }
        },
        group_of_message_template: {
            new_title: 'New group',
            edit_title: 'Edit group',
            add_template: 'Add template'
        },
        group_of_whatsapp_template: {
            new_title: 'New group',
            edit_title: 'Edit group',
            add_template: 'Add template'
        },
        disposition_form: {
            form: 'Form',
            record: 'Record',
            management: 'Management'
        },
        media_uploader: {
            title: 'File management'
        },
        message_transfer: {
            title: 'Transfer chat'
        },
        last_conversation: {
            title: 'Last Conversation'
        },
        conversations: {
            answered: 'Answered',
            new: 'New',
            expired_conversation: 'Expired conversation',
            restart_conversation: 'Restart conversation',
            error_conversation_detail: 'Could not start the Conversation correctly',
            error_conversation: 'Wrong conversation',
            attachment_error_detail: 'Some attachments were sent with errors. Code {code}. Contact your administrator.'
        },
        contact: {
            new: 'Create contact',
            edit: 'Edit contact',
            detail: 'Contact information',
            info: 'The contact is not yet registered, you can identify it',
            settings: {
                show_info: 'Show information',
                edit_info: 'Edit user'
            }
        },
        reports: {
            general: {
                title: 'WhatsApp general report',
                general_report: 'General report',
                sent_messages: 'Sent messages',
                received_messages: 'Received messages',
                interactions_started: 'Interactions started',
                attended_chats: 'Active chats',
                not_attended_chats: 'Inactive chats',
                inbound_chats_attended: 'Incoming Active chats',
                inbound_chats_not_attended: 'Incoming Inactive chats',
                inbound_chats_expired: 'Expired incoming chats',
                outbound_chats_attended: 'Outbound Active chats',
                outbound_chats_not_attended: 'Outbound Inactive chats',
                outbound_chats_expired: 'Expired outgoing chats',
                outbound_chats_failed: 'Failed outbound chats'
            },
            campaign: {
                conversation: {
                    title: 'Conversation report',
                    table_title: 'Conversation list',
                    detail_title: 'Detail of the conversation',
                    system_closed: 'System Closed?',
                    transfer_event: 'Transfer event',
                    transfer_to_agent: 'Transfer to agent: {agent}',
                    transfer_to_campaign: 'Transfer to campaign: {campaign}'
                }
            }
        }
    },
    facebook: {
        message_template: {
            new_title: 'New message template',
            edit_title: 'Edit message template'
        },
        facebook_template: {
            new_title: 'New Facebook template',
            edit_title: 'Edit Facebook template'
        },
        page: {
            new_title: 'create facebook page',
            edit_title: 'edit facebook page',
            tipos_de_destino: {
                campana: 'Campaign',
                interactivo: 'Interactive'
            },
            step1: {
                title: 'Basic data'
            },
            step2: {
                title: 'Channel data',
                webhook: 'Webhook',
                page_info: 'Page info'
            },
            step3: {
                title: 'Derivation data',
                display_name: 'Name:',
                display_description: 'Description:',
                message: 'Messages',
                destination: 'Destination',
                time_group: 'Time group',
                empty_options: 'There must be at least one destination option'
            },
            option_form: {
                new_title: 'New option',
                edit_title: 'Edit option'
            }
        },
        group_of_message_template: {
            new_title: 'New group',
            edit_title: 'Edit group',
            add_template: 'Add template'
        },
        group_of_whatsapp_template: {
            new_title: 'New group',
            edit_title: 'Edit group',
            add_template: 'Add template'
        },
        disposition_form: {
            form: 'Form',
            record: 'Record',
            management: 'Management'
        },
        media_uploader: {
            title: 'File management'
        },
        message_transfer: {
            title: 'Transfer chat'
        },
        conversations: {
            answered: 'Answered',
            new: 'New',
            expired_conversation: 'Expired conversation',
            restart_conversation: 'Restart conversation',
            error_conversation_detail: 'Could not start the Conversation correctly',
            error_conversation: 'Wrong conversation',
            anonymous_user: 'Anonymous User'
        },
        contact: {
            new: 'Create contact',
            edit: 'Edit contact',
            detail: 'Contact information',
            info: 'The contact is not yet registered, you can identify it',
            search_hint: 'You can search by name, phone or page_client_id. A match is suggested by',
            suggested_match: 'Suggested match',
            create_fallback_hint: 'If you do not find a match in the search above, the form below creates a new contact.',
            settings: {
                show_info: 'Show information',
                edit_info: 'Edit user'
            }
        },
        reports: {
            general: {
                title: 'WhatsApp general report',
                meta_title: 'Meta/Facebook Reports',
                general_report: 'General report',
                sent_messages: 'Sent messages',
                received_messages: 'Received messages',
                interactions_started: 'Interactions started',
                attended_chats: 'Active chats',
                not_attended_chats: 'Inactive chats',
                inbound_chats_attended: 'Incoming Active chats',
                inbound_chats_not_attended: 'Incoming Inactive chats',
                inbound_chats_expired: 'Expired incoming chats',
                outbound_chats_attended: 'Outbound Active chats',
                outbound_chats_not_attended: 'Outbound Inactive chats',
                outbound_chats_expired: 'Expired outgoing chats',
                outbound_chats_failed: 'Failed outbound chats'
            },
            campaign: {
                conversation: {
                    title: 'Conversation report',
                    meta_title: 'Meta/Facebook Conversations',
                    meta_detail_title: 'Meta/Facebook Conversation Detail',
                    page: 'Page',
                    table_title: 'Conversation list',
                    detail_title: 'Detail of the conversation',
                    system_closed: 'System Closed?'
                }
            }
        }
    },
    instagram: {
        accounts: {
            title: 'Instagram Accounts',
            new_title: 'New Instagram Account',
            edit_title: 'Edit Instagram Account',
            username_label: 'Instagram Username',
            template_entity: 'Instagram template'
        },
        conversations: {
            expired_conversation: 'Expired conversation'
        },
        contact: {
            search_hint: 'You can search by name, phone or IG ID. A match is suggested by',
            suggested_match: 'Suggested match',
            create_fallback_hint: 'If you do not find a match in the search above, the form below creates a new contact.'
        },
        reports: {
            general: {
                title: 'Instagram Reports'
            },
            campaign: {
                conversation: {
                    title: 'Instagram Conversations',
                    detail_title: 'Instagram Conversation Detail',
                    account: 'Instagram Account'
                }
            }
        }
    },
    external_sites_modal: {
        detail_title: 'External site information'
    },
    dashboard_supervision_loading: {
        title: 'Loading dashboard',
        subtitle: 'Preparing indicators, campaigns and recent activity.'
    },
    ivrs_destination: {
        timeout_default_title: 'Destination for time out'
    },
    email: {
        agent: {
            title: 'Email',
            refresh: 'Refresh',
            restore: 'Restore',
            fullscreen: 'Fullscreen',
            back_to_inbox: 'Back to inbox',
            close: 'Close',
            tab_assigned: 'Assigned',
            tab_new_reopened: 'New / Reopened',
            tab_waiting_client: 'Waiting for client',
            empty_assigned: 'No assigned conversations',
            empty_new: 'No new emails',
            empty_waiting_client: 'No emails waiting for client reply',
            no_subject: '(no subject)',
            contact_data: 'Contact info',
            disposition: 'Disposition',
            disposition_tooltip: 'Disposition and close conversation',
            unassign: 'Unassign',
            unassign_tooltip: 'Return to queue as new',
            agent_label: 'Agent',
            to: 'To',
            cc: 'CC',
            bcc: 'BCC',
            cc_bcc_button: 'CC / BCC',
            comma_separated_placeholder: 'separate with commas',
            subject: 'Subject',
            attach_files: 'Attach files',
            emojis: '😊 Emojis',
            reply_unassign: 'Reply & Unassign',
            reply_keep: 'Reply & Keep handling',
            reply_dispose: 'Reply & Disposition',
            save_contact_title: 'Save contact',
            cancel: 'Cancel',
            save: 'Save',
            disposition_title: 'Disposition',
            disposition_label: 'Disposition',
            choose_option: 'Choose an option',
            subdisposition_label: 'Sub-disposition',
            comments: 'Comments',
            disposition_and_close: 'Disposition and close',
            unassigned_summary: 'Unassigned',
            unassigned_detail: 'The email was returned to the queue as new.',
            send_error_summary: 'Send error',
            send_error_detail: 'Could not send the email.',
            sent_summary: 'Sent',
            sent_detail: 'The email was sent.',
            new_email_summary: 'New email',
            new_email_from: 'New email from {who}',
            new_email_arrived: 'A new email arrived',
            management_form_summary: 'Management form',
            missing_required_fields: 'Fill in the required fields: {fields}',
            disposition_error_summary: 'Could not disposition',
            disposition_error_detail: 'Could not disposition the conversation.',
            take: 'Take',
            msg_short: 'msg',
            inbound: 'Inbound',
            outbound: 'Outbound',
            status: {
                new: 'New',
                reopened: 'Reopened',
                assigned: 'Assigned',
                in_progress: 'In progress',
                answered: 'Answered',
                closed: 'Closed'
            }
        }
    }
};
