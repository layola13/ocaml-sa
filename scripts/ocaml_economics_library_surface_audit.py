#!/usr/bin/env python3
"""Audit: the OCaml economics library surface.

No earlier audit pinned the established economics
library surface (found 2026-12-29): microeconomics
and macroeconomics, econometrics, monetary and fiscal
policy, supply and demand, elasticity, market
structure from perfect competition to monopoly and
oligopoly, externalities and public goods, game
theory and mechanism design, growth and business
cycles, trade and exchange rates, labour, health,
development and environmental economics are how
economics software is written, and a user project
written against one of them has no step here; the
finance audit pins financial markets, the government
audit pins the state, the sociology audit pins
society and the philosophy audit pins philosophy,
none pins economics itself. Census: all 443 tracked
.ml name none of the 652 economics words below, quoted
or bare; the ambiguous words appear only exactly as
censused -- allocation/budget/capital/central/consumer/
cost/cycle/debt/demand/distribution/efficiency/
environment/exchange/expansion/global/growth/land/
local/loss/migration/multiplier/option/policy/
population/price/private/producer/public/quota/rate/
resource/saving/service/share/stock/supply/tax/trade/
trust/value/values only compiler, build, runtime and
vendored senses -- and no tracked economics-token path
exists besides this audit. The surface here is the
vendored stdlib core plus the SA extern host contract;
economics tooling is the host side of the contract,
deliberately. That shape should change only
deliberately, not drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent economics-library names appear nowhere in
  any tracked .ml, quoted included;
- ambiguous word totals exactly as censused;
- no tracked economics-token path besides this audit;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_economics_library_surface_audit.py
"""

import collections
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
BIN_ML = ["bin/dce.ml", "bin/main.ml", "bin/spawn_plan.ml"]
STDLIB_ML = ['stdlib/arg.ml', 'stdlib/array.ml', 'stdlib/atomic.ml', 'stdlib/bool.ml', 'stdlib/buffer.ml', 'stdlib/bytes.ml', 'stdlib/camlinternalAtomic.ml', 'stdlib/camlinternalFormat.ml', 'stdlib/camlinternalFormatBasics.ml', 'stdlib/char.ml', 'stdlib/condition.ml', 'stdlib/ephemeron.ml', 'stdlib/event.ml', 'stdlib/filename.ml', 'stdlib/format.ml', 'stdlib/fun.ml', 'stdlib/hashtbl.ml', 'stdlib/in_channel.ml', 'stdlib/int.ml', 'stdlib/list.ml', 'stdlib/map.ml', 'stdlib/marshal.ml', 'stdlib/mutex.ml', 'stdlib/obj.ml', 'stdlib/option.ml', 'stdlib/out_channel.ml', 'stdlib/printexc.ml', 'stdlib/printf.ml', 'stdlib/queue.ml', 'stdlib/random.ml', 'stdlib/result.ml', 'stdlib/scanf.ml', 'stdlib/semaphore.ml', 'stdlib/seq.ml', 'stdlib/set.ml', 'stdlib/stack.ml', 'stdlib/string.ml', 'stdlib/thread.ml', 'stdlib/uchar.ml', 'stdlib/unix.ml', 'stdlib/weak.ml']
ZERO_WORDS = ['absolute_advantage', 'absolute_poverty', 'abundance_economics', 'abundance_economy', 'adam_smith', 'adverse_selection', 'agricultural_economics', 'agricultural_economist', 'agriculture_economics', 'agriculture_economy', 'alfred_marshall', 'allocation_economics', 'allocation_economy', 'amartya_sen', 'antitrust', 'arthur_pigou', 'asymmetric_information', 'auction_theory', 'austerity', 'avoidance_economics', 'avoidance_economy', 'balance_of_payments', 'banking_economics', 'banking_economy', 'behavioral_economics', 'behavioral_economist', 'behavioural_economics', 'behavioural_economist', 'biases_economics', 'biases_economy', 'blue_economy', 'bounded_rationality_economics', 'bounded_rationality_economy', 'break_even_point', 'budget_constraint', 'budget_deficit', 'budget_surplus', 'business_cycle', 'cap_and_trade', 'capital_account', 'capital_economics', 'capital_economy', 'capital_gains_tax', 'capital_stock', 'carbon_economics', 'carbon_economy', 'carbon_pricing', 'carbon_tax', 'carl_menger', 'cartel', 'central_bank', 'central_banking', 'circular_economy', 'classical_economics', 'classical_economist', 'climate_economics', 'climate_economist', 'climate_economy', 'coase_theorem', 'cobb_douglas', 'collective_action_economics', 'collusion', 'command_economy', 'common_market', 'commons_economics', 'comparative_advantage', 'competition_economics', 'competition_economy', 'compliance_economics', 'compliance_economy', 'consumer_price_index', 'consumer_surplus', 'consumer_theory', 'consumption_economics', 'consumption_economy', 'consumption_function', 'contract_theory_economics', 'corporate_tax', 'corruption_economics', 'corruption_economy', 'cost_function', 'creative_economy', 'credit_economics', 'credit_economy', 'crime_economics', 'cross_elasticity', 'cultural_capital_economics', 'cultural_capital_economy', 'cultural_economics', 'currency_appreciation', 'currency_devaluation', 'current_account', 'customs_union', 'david_ricardo', 'deadweight_loss', 'debt_economics', 'debt_economy', 'debt_to_gdp', 'deficit_economics', 'deficit_economy', 'deficit_spending', 'deflation', 'demand_curve', 'demand_side_economics', 'depreciation_economics', 'depression_economics', 'deregulation_economics', 'deregulation_economy', 'developed_economy', 'developing_economy', 'development_economics', 'development_economist', 'development_economy', 'digital_economics', 'digital_economist', 'diminishing_returns', 'diseconomies_of_scale', 'disincentives_economics', 'disincentives_economy', 'disinflation', 'distribution_economics', 'distribution_economy', 'douglass_north', 'duopoly', 'ecological_economics', 'ecological_economist', 'econometric', 'econometrics', 'economic_abundance', 'economic_agriculture', 'economic_allocation', 'economic_avoidance', 'economic_banking', 'economic_biases', 'economic_bounded_rationality', 'economic_capital', 'economic_carbon', 'economic_climate', 'economic_competition', 'economic_compliance', 'economic_consumption', 'economic_corruption', 'economic_credit', 'economic_cultural_capital', 'economic_debt', 'economic_deficit', 'economic_deregulation', 'economic_development', 'economic_disincentives', 'economic_distribution', 'economic_education', 'economic_efficiency', 'economic_emissions', 'economic_energy', 'economic_enforcement', 'economic_entrepreneurship', 'economic_environment', 'economic_equity', 'economic_evasion', 'economic_expansion', 'economic_expectations', 'economic_expenditure', 'economic_externality', 'economic_fairness', 'economic_finance', 'economic_financial_capital', 'economic_fraud', 'economic_globalisation', 'economic_globalization', 'economic_governance', 'economic_growth', 'economic_health', 'economic_heuristics', 'economic_history', 'economic_housing', 'economic_human_capital', 'economic_incentives', 'economic_industry', 'economic_inequality', 'economic_inflation', 'economic_innovation', 'economic_institutions', 'economic_insurance', 'economic_intellectual_capital', 'economic_investment', 'economic_justice', 'economic_labor', 'economic_labour', 'economic_land', 'economic_liberalisation', 'economic_liberalization', 'economic_migration', 'economic_monopoly', 'economic_natural_capital', 'economic_norms', 'economic_nudges', 'economic_oligopoly', 'economic_penalties', 'economic_pension', 'economic_physical_capital', 'economic_pollution', 'economic_population', 'economic_poverty', 'economic_price', 'economic_privatisation', 'economic_privatization', 'economic_productivity', 'economic_profit', 'economic_quota', 'economic_rationality', 'economic_recovery', 'economic_redistribution', 'economic_regulation', 'economic_rent', 'economic_resilience', 'economic_resource', 'economic_retirement', 'economic_revenue', 'economic_rewards', 'economic_risk', 'economic_sanctions', 'economic_savings', 'economic_scarcity', 'economic_services', 'economic_social_capital', 'economic_subsidy', 'economic_surplus', 'economic_sustainability', 'economic_tariff', 'economic_taxation', 'economic_technology', 'economic_thought', 'economic_trade', 'economic_transport', 'economic_trust', 'economic_uncertainty', 'economic_unemployment', 'economic_union', 'economic_urbanisation', 'economic_urbanization', 'economic_vulnerability', 'economic_wage', 'economic_welfare', 'economics', 'economies_of_scale', 'economist', 'economists', 'education_economics', 'education_economy', 'efficiency_economics', 'efficiency_economy', 'elasticity', 'elinor_ostrom', 'emerging_market', 'emissions_economics', 'emissions_economy', 'emissions_trading', 'endogenous_growth', 'energy_economics', 'energy_economist', 'energy_economy', 'enforcement_economics', 'enforcement_economy', 'entrepreneurship_economics', 'entrepreneurship_economy', 'environment_economics', 'environment_economy', 'environmental_economics', 'environmental_economist', 'environmental_tax', 'equity_economics', 'equity_economy', 'eugen_bohm_bawerk', 'evasion_economics', 'evasion_economy', 'evolutionary_economics', 'evolutionary_economist', 'exchange_rate', 'excise_tax', 'expectations_economics', 'expectations_economy', 'expenditure_economics', 'expenditure_economy', 'experimental_economics', 'experimental_economist', 'export_subsidy', 'externalities', 'externality', 'externality_economics', 'externality_economy', 'factor_markets', 'fairness_economics', 'fairness_economy', 'feminist_economics', 'feminist_economist', 'finance_economics', 'finance_economy', 'financial_capital_economics', 'financial_capital_economy', 'fiscal_economics', 'fiscal_economist', 'fiscal_policy', 'fiscal_stimulus', 'fiscal_union', 'fisheries_economics', 'fixed_exchange', 'flat_tax', 'floating_exchange', 'foreign_exchange', 'forestry_economics', 'fraud_economics', 'fraud_economy', 'free_rider', 'free_trade', 'friedrich_hayek', 'game_theory', 'gary_becker', 'gdp', 'general_equilibrium', 'gerard_debreu', 'gig_economy', 'gini_coefficient', 'globalisation_economics', 'globalisation_economy', 'globalization_economics', 'globalization_economy', 'gnp', 'governance_economics', 'governance_economy', 'green_economy', 'gross_domestic_product', 'growth_economics', 'growth_economy', 'growth_model', 'health_economics', 'health_economist', 'health_economy', 'heterodox_economics', 'heterodox_economist', 'heuristics_economics', 'heuristics_economy', 'history_of_economic_thought', 'housing_economics', 'housing_economy', 'human_capital', 'human_capital_economics', 'human_capital_economy', 'hyman_minsky', 'hyperinflation', 'import_quota', 'incentives_economics', 'incentives_economy', 'income_elasticity', 'income_inequality', 'income_tax', 'indifference_curve', 'industrial_economics', 'industrial_economist', 'industrial_policy', 'industry_economics', 'industry_economy', 'inequality_economics', 'inequality_economy', 'inflation', 'inflation_economics', 'inflation_economy', 'informal_economy', 'information_economics', 'innovation_economics', 'innovation_economist', 'innovation_economy', 'institutional_economics', 'institutional_economist', 'institutions_economics', 'institutions_economy', 'insurance_economics', 'insurance_economy', 'intellectual_capital_economics', 'intellectual_capital_economy', 'interest_rate', 'investment_economics', 'investment_economy', 'irving_fisher', 'isocost', 'isoquant', 'james_buchanan', 'joan_robinson', 'john_hicks', 'john_maynard_keynes', 'joseph_stiglitz', 'justice_economics', 'justice_economy', 'karl_marx_economics', 'kenneth_arrow', 'keynesian', 'keynesian_economics', 'keynesian_economist', 'knowledge_economy', 'knut_wicksell', 'kuznets_curve', 'labor_economics', 'labor_economist', 'labor_economy', 'labor_market', 'labour_economics', 'labour_economist', 'labour_economy', 'labour_market', 'laffer_curve', 'land_economics', 'land_economy', 'law_and_economics', 'leon_walras', 'liberalisation_economics', 'liberalisation_economy', 'liberalization_economics', 'liberalization_economy', 'liquidity_trap', 'macro_economics', 'macro_economist', 'macroeconomics', 'mainstream_economics', 'marginal_cost', 'marginal_propensity_to_consume', 'marginal_revenue', 'marginal_utility', 'market_economy', 'market_failure', 'market_structure', 'marxian_economics', 'marxian_economist', 'matching_theory', 'mechanism_design', 'micro_economics', 'micro_economist', 'microeconomics', 'migration_economics', 'migration_economy', 'milton_friedman', 'minimum_wage_economics', 'mixed_economy', 'monetarism', 'monetarist', 'monetary_economics', 'monetary_economist', 'monetary_policy', 'monetary_union', 'monopolistic_competition', 'monopoly', 'monopoly_economics', 'monopoly_economy', 'monopsony', 'moral_hazard', 'nash_equilibrium', 'national_income', 'natural_capital_economics', 'natural_capital_economy', 'neoclassical_economics', 'neoclassical_economist', 'network_effects_economics', 'neuroeconomics', 'nominal_interest', 'norms_economics', 'norms_economy', 'nudges_economics', 'nudges_economy', 'okun_law', 'oligopoly', 'oligopoly_economics', 'oligopoly_economy', 'opportunity_cost', 'output_gap', 'pareto_efficiency', 'pareto_optimal', 'parity_purchasing', 'partial_equilibrium', 'paul_samuelson', 'payroll_tax', 'penalties_economics', 'penalties_economy', 'pension_economics', 'pension_economy', 'perfect_competition', 'phillips_curve', 'physical_capital_economics', 'physical_capital_economy', 'piero_sraffa', 'pigouvian_tax', 'planned_economy', 'platform_economics', 'platform_economist', 'political_economy', 'pollution_economics', 'pollution_economy', 'population_economics', 'population_economy', 'potential_output', 'poverty_economics', 'poverty_economy', 'poverty_line', 'poverty_rate', 'predatory_pricing', 'price_discrimination', 'price_economics', 'price_economy', 'price_elasticity', 'price_fixing', 'price_index', 'principal_agent', 'privatisation_economics', 'privatisation_economy', 'privatization_economics', 'privatization_economy', 'producer_price_index', 'producer_surplus', 'producer_theory', 'production_function', 'productivity_economics', 'productivity_economy', 'productivity_growth', 'profit_economics', 'profit_economy', 'profit_maximization', 'progressive_tax', 'property_rights_economics', 'protectionism', 'public_choice', 'public_debt', 'public_economics', 'public_economist', 'public_goods', 'purchasing_power', 'quantitative_easing', 'quota_economics', 'quota_economy', 'quota_import', 'rationality_economics', 'rationality_economy', 'real_interest', 'recession', 'redistribution_economics', 'redistribution_economy', 'regional_economics', 'regional_economist', 'regressive_tax', 'regulation_economics', 'regulation_economy', 'regulatory_capture', 'relative_poverty', 'rent_economics', 'rent_economy', 'rent_seeking', 'reserves_foreign', 'resilience_economics', 'resilience_economy', 'resource_economics', 'resource_economist', 'resource_economy', 'retirement_economics', 'retirement_economy', 'revenue_economics', 'revenue_economy', 'revenue_maximization', 'rewards_economics', 'rewards_economy', 'risk_economics', 'risk_economy', 'robert_s', 'ronald_coase', 'sales_tax', 'sanctions_economics', 'sanctions_economy', 'savings_economics', 'savings_economy', 'savings_rate', 'scarcity_economics', 'scarcity_economy', 'scope_economies', 'services_economics', 'services_economy', 'shadow_economy', 'sharing_economy', 'shutdown_point', 'social_capital_economics', 'social_capital_economy', 'social_welfare_function', 'solow_model', 'sovereign_debt', 'spatial_economics', 'sports_economics', 'stagflation', 'subsidy_economics', 'subsidy_economy', 'sunk_cost', 'supply_and_demand', 'supply_curve', 'supply_side_economics', 'surplus_economics', 'surplus_economy', 'sustainability_economics', 'sustainability_economy', 'tariff', 'tariff_economics', 'tariff_economy', 'tariffs', 'tax_burden', 'tax_incidence', 'taxation_economics', 'taxation_economy', 'technology_economics', 'technology_economy', 'total_factor_productivity', 'trade_agreement', 'trade_deficit', 'trade_economics', 'trade_economist', 'trade_economy', 'trade_surplus', 'tragedy_of_the_commons', 'transaction_costs', 'transition_economy', 'transport_economics', 'transport_economy', 'trickle_down_economics', 'trust_economics', 'trust_economy', 'uncertainty_economics', 'uncertainty_economy', 'underground_economy', 'unemployment', 'unemployment_economics', 'unemployment_economy', 'urban_economics', 'urban_economist', 'urbanisation_economics', 'urbanisation_economy', 'urbanization_economics', 'urbanization_economy', 'utilitarian_welfare', 'utility_maximization', 'value_added_tax', 'vilfredo_pareto', 'vulnerability_economics', 'vulnerability_economy', 'wage_economics', 'wage_economy', 'wage_rigidity', 'water_economics', 'wealth_inequality', 'welfare_economics', 'welfare_economy', 'yield_curve']
QUOTED_ZERO = ['"economics"', '"microeconomics"', '"macroeconomics"', '"econometrics"', '"inflation"', '"gdp"']
WORD_TOTALS = {'allocation': 125, 'allocations': 20, 'boom': 61, 'bubble': 2, 'budget': 98, 'budgets': 8, 'capital': 1, 'central': 1, 'consumer': 9, 'consumers': 3, 'corruption': 5, 'cost': 39, 'costs': 29, 'crash': 13, 'crashes': 2, 'credit': 1, 'cycle': 85, 'cycles': 13, 'debt': 6, 'demand': 6, 'distribution': 1, 'efficiency': 3, 'environment': 97, 'exchange': 6, 'expansion': 11, 'future': 2, 'global': 28, 'growth': 16, 'human': 3, 'insurance': 1, 'land': 271, 'local': 75, 'loss': 5, 'migration': 9, 'multiplier': 1, 'natural': 2, 'norm': 1, 'option': 177, 'options': 12, 'physical': 32, 'policy': 5, 'population': 7, 'price': 18, 'prices': 2, 'private': 9, 'producer': 10, 'producers': 9, 'public': 9, 'quota': 7, 'rate': 10, 'rates': 3, 'resource': 1, 'saving': 5, 'service': 8, 'services': 1, 'share': 59, 'shares': 10, 'stock': 451, 'supply': 2, 'tax': 7, 'trade': 5, 'transport': 1, 'trust': 6, 'trusts': 4, 'utilities': 2, 'value': 438, 'values': 128}
SELF = "scripts/ocaml_economics_library_surface_audit.py"


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read_text(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8",
              errors="ignore") as f:
        return f.read()


out = subprocess.run(["git", "ls-files"], cwd=ROOT,
                     capture_output=True, text=True, timeout=30)
tracked = out.stdout.splitlines()
check("tracked census at least 750", len(tracked) >= 750,
      "%d tracked" % len(tracked))
bin_ml = sorted(p for p in tracked
                if p.startswith("bin/") and p.endswith(".ml"))
check("bin .ml set is exactly the known three",
      bin_ml == BIN_ML, str(bin_ml))
stdlib_ml = sorted(p for p in tracked
                   if p.startswith("stdlib/")
                   and p.endswith(".ml"))
check("vendored stdlib .ml set exactly as censused",
      stdlib_ml == STDLIB_ML, str(stdlib_ml))
all_ml = [p for p in tracked if p.endswith(".ml")]
texts = {p: read_text(p) for p in all_ml}
# Token census: every pinned word is [a-z0-9_]+, so a token
# count is exactly the word-boundary count, in one pass.
tokens = collections.Counter()
for p in all_ml:
    tokens.update(re.findall(r"[A-Za-z0-9_]+", texts[p]))
zero_hits = {w: tokens[w] for w in ZERO_WORDS if tokens[w]}
check("absent economics-library names nowhere in tracked .ml",
      not zero_hits, str(zero_hits))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        cnt = texts[p].count(token)
        if cnt:
            quoted_hits[p + " " + token] += cnt
check("quoted absent economics-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    check("word total %s exactly as censused" % word,
          tokens[word] == expected,
          "%d != %d" % (tokens[word], expected))
paths = sorted(
    p for p in tracked
    if re.search(r"economics|economist|econometric", p.lower())
    and p != SELF)
check("no tracked economics-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
