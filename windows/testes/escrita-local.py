#!/usr/bin/env python3
"""Confere a trava de escrita externa dos conectores desta máquina (windows/escrita-local.toml).

    python windows/testes/escrita-local.py

Manda ao hook instalado um evento por ferramenta, como o Claude Code faz, e compara a resposta:
"livre" é silêncio e "pergunta" é a confirmação na tela. Nada é enviado aos serviços, e o registro
de uso vai para uma pasta temporária.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

CASA = Path.home()
LANCADOR = CASA / '.config/orison/hook-windows.py'
HOOK = CASA / 'dotfiles/bin/bin/escrita-externa'

LIVRE = {
    'claude_ai_META_MCP': """
        ads_account_get_activity_logs ads_catalog_event_source_get ads_catalog_event_source_get_catalogs
        ads_catalog_event_source_get_health ads_catalog_event_source_get_recommendations
        ads_catalog_get_businesses ads_catalog_get_data_sources ads_catalog_get_diagnostics
        ads_catalog_get_dynamic_ads_health ads_catalog_get_feed_rules
        ads_catalog_get_product_feed_upload_sessions ads_catalog_get_suggested_filter
        ads_catalog_list_catalogs ads_catalog_list_dpa_eligible_catalogs ads_catalog_list_guidance
        ads_catalog_list_image_templates ads_catalog_list_partner_integrations
        ads_catalog_list_product_feeds ads_catalog_list_product_sets ads_catalog_list_products
        ads_catalog_list_video_template_assets ads_catalog_list_video_templates
        ads_experiment_abtest_get_test ads_experiment_check_eligibility ads_experiment_lift_get_test
        ads_experiment_list_tests ads_get_ad_account_custom_audiences ads_get_ad_account_pages
        ads_get_ad_accounts ads_get_ad_entities ads_get_ad_images ads_get_ad_preview
        ads_get_ad_preview_screenshot ads_get_ad_videos ads_get_async_result ads_get_creative_ads
        ads_get_creatives ads_get_custom_audience ads_get_custom_audience_adsets
        ads_get_customconversions ads_get_dataset_details ads_get_dataset_quality ads_get_dataset_stats
        ads_get_datasets ads_get_errors ads_get_field_context ads_get_help_article ads_get_ig_accounts
        ads_get_ig_media ads_get_opportunity_score ads_get_pages_for_business ads_get_user_pages
        ads_insights_advertiser_context ads_insights_anomaly_signal
        ads_insights_auction_ranking_benchmarks ads_insights_industry_benchmark
        ads_insights_performance_trend ads_insights_performance_vs_peers ads_library_search
        ads_log_ui_interaction ads_permission_list_assigned_assets ads_permission_list_assigned_users
        ads_permission_list_business_users ads_permission_preview_set_asset_permissions
        ads_pixel_event_read ads_pixel_parameter_read offer_report""",
    'claude_ai_Disparo_Maker': """
        como_montar_fluxo contexto criar_disparo destinatarios duplicar_disparo editar_fluxo
        editar_publico editar_textos etiquetas listar_automacoes listar_disparos pausar_automacao
        pausar_disparo pedidos pessoa preparar_publico previa_publico renomear_bloco resultados
        salvar_fluxo_json templates ver_automacao ver_disparo ver_fluxo""",
    'claude_ai_OdontoChat': """
        anexar_do_drive contexto descartar_rascunhos fila mensagem preparar_anexo
        preparar_cancelamento preparar_edicao preparar_pausa preparar_programacao preparar_retomada""",
}
PERGUNTA = {
    'claude_ai_META_MCP': """
        ads_activate_entity ads_boost_ig_post ads_catalog_create ads_catalog_create_feed_rule
        ads_catalog_create_product_feed ads_catalog_create_product_feed_upload_session
        ads_catalog_create_product_set ads_catalog_create_video_template ads_catalog_delete_product
        ads_catalog_delete_video_template ads_catalog_event_source_connect
        ads_catalog_event_source_disconnect ads_catalog_product_create ads_catalog_product_feed_delete
        ads_catalog_product_feed_delete_rule ads_catalog_product_set_delete ads_catalog_update_catalog
        ads_catalog_update_feed_rule ads_catalog_update_product ads_catalog_update_product_feed
        ads_catalog_update_product_set ads_create_ad ads_create_ad_set ads_create_campaign
        ads_create_creative ads_create_custom_audience ads_create_upload_url
        ads_creative_create_image_variations ads_creative_delete ads_creative_update
        ads_creative_update_image_elements ads_creative_upload_local_image ads_creative_upload_media
        ads_dataset_create ads_dataset_send_events ads_dataset_update_automatic_matching
        ads_delete_custom_audience ads_delete_local_ad_image ads_duplicate_entity
        ads_experiment_abtest_create_test ads_experiment_abtest_update_test
        ads_experiment_lift_create_test ads_finalize_local_ad_image_upload ads_finalize_upload
        ads_permission_set_asset_permissions ads_pixel_event_create ads_pixel_event_delete
        ads_pixel_event_update ads_pixel_parameter_create ads_pixel_parameter_delete
        ads_pixel_parameter_update ads_update_custom_audience ads_update_entity
        ferramenta_que_ainda_nao_existe""",
    'claude_ai_Disparo_Maker': """
        agendar ativar_automacao cancelar_disparo criar_automacao desmarcar_agendamento disparar
        editar_automacao enviar_teste retomar_disparo testar_automacao ferramenta_que_ainda_nao_existe""",
    'claude_ai_OdontoChat': 'confirmar ferramenta_que_ainda_nao_existe',
    # A trava do repositório continua valendo para os conectores que ele já cobria
    'claude_ai_Gmail': 'ferramenta_que_ainda_nao_existe',
}


def decidir(servico, ferramenta, estado):
    evento = {'hook_event_name': 'PreToolUse', 'tool_name': f'mcp__{servico}__{ferramenta}', 'tool_input': {}}
    r = subprocess.run([sys.executable, '-X', 'utf8', str(LANCADOR), '--hook', str(HOOK), 'hook'],
                       input=json.dumps(evento), capture_output=True, text=True, encoding='utf-8',
                       env={**os.environ, 'ESCRITA_EXTERNA_ESTADO': estado})
    if r.returncode:
        return f'codigo {r.returncode}: {r.stderr.strip()[:200]}'
    if not r.stdout.strip():
        return 'livre'
    saida = json.loads(r.stdout)['hookSpecificOutput']
    if 'inválido' in saida['permissionDecisionReason']:
        return f"política inválida: {saida['permissionDecisionReason']}"
    return {'ask': 'pergunta', 'deny': 'nega'}[saida['permissionDecision']]


def main():
    certos, erros = 0, []
    with tempfile.TemporaryDirectory() as estado:
        for esperado, grupos in (('livre', LIVRE), ('pergunta', PERGUNTA)):
            for servico, nomes in grupos.items():
                for ferramenta in nomes.split():
                    obtido = decidir(servico, ferramenta, estado)
                    if obtido == esperado:
                        certos += 1
                    else:
                        erros.append(f'{servico} {ferramenta}: esperado {esperado}, veio {obtido}')
        # Conector sem regra segue como antes: a trava não opina
        obtido = decidir('claude_ai_PubMed', 'search_articles', estado)
        if obtido == 'livre':
            certos += 1
        else:
            erros.append(f'conector sem regra: veio {obtido}')
    print('\n'.join(erros + [f'escrita-local: {certos} certo(s), {len(erros)} erro(s)']))
    return 1 if erros else 0


if __name__ == '__main__':
    sys.exit(main())
