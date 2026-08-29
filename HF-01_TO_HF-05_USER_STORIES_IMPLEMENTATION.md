# HF-01 إلى HF-05 — User Stories وBusiness/Technical Implementation

هذا المستند يشرح ما تم تنفيذه من **HF-01 إلى HF-05** بصياغة ثنائية اللغة.
المصطلحات التقنية الأساسية مكتوبة بالإنجليزية بين قوسين حتى تكون واضحة لفريق
الأعمال والفريق الهندسي معًا.

> **Implementation status / حالة التنفيذ:** Implemented and validated — تم التنفيذ والتحقق.
> أرقام الأسطر تشير إلى الحالة الحالية للملفات، وقد تتغير إذا تم تعديل الملفات لاحقًا.

## HF-01 — تثبيت عقد الـMVP وسيناريوهات العرض

### User Story / قصة المستخدم

**بصفتي Business Owner أو Product Manager، أريد عقدًا ثابتًا للمنتج
(Frozen MVP Contract) وسيناريوهات Demo قابلة لإعادة الإنتاج، حتى أعرف ما الذي
سيتم عرضه وما هي النتائج التجارية المتوقعة قبل بدء التطوير.**

### Business Requirements / متطلبات الأعمال

1. تعريف سيناريو **Delivery Fleet** واحد بسائق واحد، Depot، وعدد ثابت من نقاط
   التسليم، مع الأولويات ومواعيد الخدمة (Service Time Windows).
2. تعريف رحلة **Pedestrian / CoolRoute** لها Origin وDestination وثلاثة Candidate
   Routes محفوظة مسبقًا.
3. توفير Thermal Snapshots للحالة الأولية وحالة التغيير، بحيث يمكن أن يتغير
   الخيار الأفضل بعد تغير الحرارة.
4. تثبيت Construction Demo كبيانات ثابتة فقط، بدون تكامل إدارة إنشاءات حي.
5. تثبيت Business Policy Inputs مثل حدود التأخير، Detour، Material Improvement،
   Risk Thresholds، وأوزان `Balanced`/`Cooler`/`Faster`.
6. استخدام لغة آمنة للمستخدم: **modeled thermal exposure** و**relative thermal risk**؛
   وعدم تقديم Medical Advice أو Safety Guarantee.

### Technical Implementation / التنفيذ التقني

| Implementation | File and lines |
|---|---|
| عقد المنتج، قواعد KPI، السيناريوهات المتوقعة، اللغة المعتمدة وApproval Record | `docs/mvp-contract.md:1-121` |
| Policy configuration version `1.1.0` وقيم Thermal/Delivery/Pedestrian/Provider | `data/mvp_policy_config.json:1-50` |
| Scenario manifest، stable IDs، snapshots، expected outcomes، وpolicy version | `data/scenario_manifest.json:1-151` |
| Delivery scenario fixture | `data/delivery_demo.json:1-55` |
| Pedestrian routes fixture | `data/pedestrian_demo.json:1-43` |
| Construction fixed-data fixture | `data/construction_demo.json:1-50` |
| Thermal initial/changed snapshots | `data/cached_thermal_demo.json:1-116` |
| JSON schema للتحقق من عقد الـfixtures | `data/hf01_fixture_schema.json:1-980` |
| Approved user-facing terminology and disclaimers | `docs/approved-ui-copy.md:1-80` |

### Evidence / دليل التحقق

- `tests/unit/test_demo_scenarios.py:100-640` يتحقق من السيناريوهات، policy
  version، IDs، expected outcomes، واتجاهات KPI.
- `tests/unit/schema_validator.py:1-120` يتحقق من JSON schema للـfixtures.
- جميع السيناريوهات قابلة للتحميل Offline بدون API أو Credentials.

## HF-02 — هيكل المشروع والـConfiguration وQuality Baseline

### User Story / قصة المستخدم

**بصفتي Technical Lead أو Developer، أريد Project Skeleton وTyped Configuration
وQuality Gates جاهزة، حتى يعمل التطبيق محليًا وعلى Hugging Face Spaces بدون أسرار
أو اعتماد على مزود خارجي.**

### Business Requirements / متطلبات الأعمال

1. تشغيل التطبيق في **Demo Mode** بدون API Keys.
2. إدارة الإعدادات من Environment Variables وملف `.env`، وليس من UI أو source code.
3. رفض القيم غير الصحيحة مثل negative limits وinvalid provider settings عند startup.
4. حماية Secrets باستخدام `SecretStr` ومنع ظهورها في `repr` أو logs.
5. توفير أوامر ثابتة للتثبيت، التشغيل، linting، formatting، والاختبارات.

### Technical Implementation / التنفيذ التقني

| Implementation | File and lines |
|---|---|
| Python/package metadata، Python 3.11+، dependencies، pytest وRuff configuration | `pyproject.toml:1-39` |
| Minimal Gradio entry point | `app.py:1-80` |
| Typed settings، policy sections، limits، SecretStr، live-mode validation | `src/config.py:1-190` |
| HTTPS endpoint validation للـFortyGuard | `src/config.py:182-190` |
| Secret redaction filter وlogging setup | `src/config.py:192-250` |
| Safe runtime defaults and configuration version | `.env.example:1-22` |
| Project packages: domain/providers/engines/services/agents/policies/ui | `src/:1` and package `__init__.py` files |

### Evidence / دليل التحقق

- `tests/unit/test_config.py:1-150` يغطي defaults، invalid limits، live configuration،
  endpoint validation، Secret redaction، nested overrides، وnon-finite policy values.
- Quality gate المنفذ: `ruff check src tests/unit`، `ruff format --check src tests/unit`،
  و`python -m pytest -q`.

## HF-03 — Domain Models وEnums وScenario Repository

### User Story / قصة المستخدم

**بصفتي Backend Engineer أو Application Service، أريد Business Domain Contracts
متحققة ومجمّدة (Typed Immutable Domain Models)، حتى تكون كل البيانات الداخلة إلى
Providers وEngines صحيحة وقابلة للتفسير ومستقلة عن UI.**

### Business Requirements / متطلبات الأعمال

1. التحقق من Coordinates وtimestamps وdurations وroute geometry.
2. الاحتفاظ ببيانات Thermal provenance: `source`, `freshness`, observation time،
   retrieval time.
3. دعم Optional Thermal Measures بدون اختراع قيم افتراضية.
4. منع duplicate IDs وinvalid route transitions وinvalid scenario relationships.
5. تحميل JSON fixtures كـvalidated models مع actionable validation errors.
6. استخدام Enums للقيم التجارية المغلقة مثل Route Mode، Freshness، Priority،
   Preference، Indoor/Outdoor، وAction Type.

### Technical Implementation / التنفيذ التقني

| Implementation | File and lines |
|---|---|
| Shared immutable Pydantic base model وstable IDs | `src/domain/models.py:29-62` |
| `ThermalCondition` وthermal finite-value/provenance validation | `src/domain/models.py:81-144` |
| `RouteSegment` و`RoutePlan` geometry/time/total validation | `src/domain/models.py:147-216` |
| Delivery/Pedestrian/Construction/Agent domain models | `src/domain/models.py:219-445` |
| Closed domain enums | `src/domain/enums.py:1-51` |
| Scenario load, manifest validation، fixture path safety، typed parsing | `src/domain/scenario_repository.py:35-230` |
| Scenario-specific relationship validation | `src/domain/scenario_repository.py:230-520` |
| Typed domain and repository errors | `src/domain/exceptions.py:1-40` |

### Evidence / دليل التحقق

- `tests/unit/test_domain_models.py:1-105` يغطي invalid coordinates، timestamps،
  thermal data، route totals، actions، immutability.
- `tests/unit/test_scenario_repository.py:1-220` يغطي fixture loading، missing files،
  malformed JSON، unknown IDs، manifest mismatches، وrelationship errors.

## HF-04 — Provider Ports وFortyGuard/Routing Fallbacks

### User Story / قصة المستخدم

**بصفتي Operations User، أريد الحصول على Thermal وRouting data حتى عند فشل مزود
خارجي، مع معرفة مصدر البيانات ودرجة freshness، حتى لا يتوقف الـDemo ولا يتم عرض
Fallback data على أنها Live data.**

### Business Requirements / متطلبات الأعمال

1. عزل provider integrations خلف Vendor-Neutral Async Ports.
2. استخدام FortyGuard كـPrimary Live Thermal Provider فقط عند توفر Configuration
   صحيحة وIntegration Approval.
3. عند فشل Live Thermal، استخدام Cached ثم Simulated fallback مع status واضح.
4. عند فشل External Routing، استخدام Scenario-backed Demo Routes.
5. رفض malformed، oversized، incomplete، أو خارج النطاق responses.
6. الحفاظ على `source`, `freshness`, observation/retrieval times، وfallback reason.
7. عدم تسجيل API Keys أو vendor response bodies أو credentials في logs/errors.

### Technical Implementation / التنفيذ التقني

| Implementation | File and lines |
|---|---|
| Vendor-neutral `ThermalProvider`, `GeoArea`، وHTTP transport port | `src/providers/thermal/base.py:1-55` |
| FortyGuard adapter، SecretStr API key، HTTPS، timeout/retry، size/status checks | `src/providers/thermal/fortyguard.py:58-148` |
| FortyGuard response normalization، coordinate/time validation، stable snapshot ID، duplicate-point rejection | `src/providers/thermal/fortyguard.py:150-214` |
| Fixture-backed thermal provider وnamed snapshot selection | `src/providers/thermal/mock.py:23-110` |
| Vendor-neutral routing transport and external provider max-alternatives validation | `src/providers/routing/external.py:18-70` |
| Scenario-backed Demo Routing Provider and route alternative limits | `src/providers/routing/demo.py:21-50` |
| Typed provider outcomes/statuses، fallback reason invariant، safe ProviderError | `src/providers/status.py:10-62` |
| Thermal fallback، routing fallback، provider composition، live/demo factory wiring | `src/providers/factory.py:29-181` |
| Live-mode approval flag/base URL/API key and timeout configuration | `src/config.py:128-190` |

### Evidence / دليل التحقق

- `tests/unit/test_thermal_providers.py:1-300` يغطي successful mapping، invalid/oversized/
  4xx responses، timeout، coordinate/time validation، heatmap، stable IDs، وsecret safety.
- `tests/unit/test_routing_providers.py:1-230` يغطي demo routes، external validation،
  alternative limits، وrouting fallback.
- `tests/unit/test_config.py:35-115` يغطي live approval، HTTPS endpoint، وsecret redaction.

## HF-05 — Deterministic Thermal Risk وRoute Exposure

### User Story / قصة المستخدم

**بصفتي Business Owner أو Route Optimization Service، أريد حساب Relative Thermal
Risk وModeled Route Exposure بشكل deterministic، حتى أستطيع مقارنة البدائل بالأرقام
وفهم سبب اختيار route دون أن يقوم LLM بالحساب أو اختراع بيانات.**

### Business Requirements / متطلبات الأعمال

1. حساب bounded relative risk في `[0, 1]` باستخدام reference ranges وcomponent weights.
2. استخدام measures المتاحة فقط مع active-weight renormalization؛ عدم اعتبار missing
   data مساوية للصفر.
3. ربط كل Route Segment بأقرب Thermal Condition في midpoint المكاني والزمني ضمن
   tolerance policy (`2.0 km`, `30 minutes`).
4. حساب `segment exposure = normalized risk × duration minutes` وhigh-heat minutes.
5. جعل incomplete route صريحًا؛ لا يتم اعتبار segment غير المقروء باردًا.
6. توفير immutable breakdowns تشمل snapshot/source/freshness/timestamps/config version.
7. إبقاء Engine pure: لا UI، لا HTTP، لا Provider calls، لا LLM، ولا mutable session state.

### Technical Implementation / التنفيذ التقني

| Implementation | File and lines |
|---|---|
| Immutable engine DTOs، `ScoreStatus`، `MatchReason`، provenance، active-weight validation | `src/engines/models.py:1-100` |
| Relative risk formula، clamp، available-measure filtering، weight renormalization | `src/engines/thermal_risk.py:19-55` |
| Segment midpoint/time matching، Haversine distance، deterministic tie ordering | `src/engines/route_exposure.py:20-170` |
| Scoreable vs complete-route exposure/high-heat totals | `src/engines/route_exposure.py:26-47` |
| Versioned matching tolerances and thermal ranges | `data/mvp_policy_config.json:1-20` |
| Typed thermal risk settings validation | `src/config.py:43-63` |
| Formula, units, matching rules, non-medical limitation | `docs/thermal-risk-and-exposure.md:1-30` |

### Evidence / دليل التحقق

- `tests/unit/test_thermal_risk.py:1-150` يغطي clamping، bounds، monotonicity،
  renormalization، insufficient data، active weights، provenance، وconfiguration version.
- `tests/unit/test_route_exposure.py:1-240` يغطي midpoint matching، spatial/temporal
  boundaries، tie behavior، incomplete routes، scored totals، high-heat threshold،
  proportional duration، fixture determinism، وprovenance.
- `docs/thermal-risk-and-exposure.md:20-30` يوضح الفرق بين scored totals وcomplete totals.

## Cross-HF Business Outcome / النتيجة التجارية المشتركة

من HF-01 إلى HF-05 أصبح لدى المنتج أساس قابل للعرض والتوسع:

1. **Contract-first MVP:** السيناريوهات والـKPI والـpolicy rules ثابتة وقابلة للتدقيق.
2. **Offline-safe operation:** التطبيق يعمل ببيانات Demo/Cached عند غياب الخدمات الخارجية.
3. **Typed trustworthy data:** البيانات الخاطئة تفشل مبكرًا برسائل validation واضحة.
4. **Provider resilience:** فشل FortyGuard أو Routing لا يوقف تجربة العرض ولا يخفي مصدر البيانات.
5. **Deterministic heat-aware comparison:** exposure metrics قابلة للإعادة، قابلة للاختبار،
   ومناسبة لتغذية HF-06/HF-07/HF-10 دون نقل الحساب إلى LLM أو UI.

## Validation Command / أمر التحقق

```text
ruff check src tests/unit
ruff format --check src tests/unit
python -m pytest -q
python -m json.tool data/mvp_policy_config.json
python -m json.tool data/scenario_manifest.json
git diff --check
```

**Latest validation result / آخر نتيجة تحقق:** `104 passed`, Ruff clean، JSON valid،
و`git diff --check` clean.

## Self-Review Before HF-06+ / مراجعة شخصية قبل الانتقال للمهام التالية

استخدم هذا القسم كـ **Go/No-Go Checklist** قبل بدء HF-06 أو أي مهمة تعتمد على
HF-01 إلى HF-05. لا يكفي أن تكون الاختبارات خضراء؛ يجب أيضًا مراجعة القرارات
التجارية وواجهات الاستخدام القادمة (Downstream Contracts).

### 1. HF-01 — Product Contract Review / مراجعة عقد المنتج

- [ ] راجع `docs/mvp-contract.md:1-121` وتأكد أن السيناريوهات والـKPI والـExpected
  Outcomes ما زالت تمثل Demo Business Narrative المطلوب.
- [ ] تأكد أن نتائج Delivery وPedestrian المتوقعة منطقية تجاريًا، وليس فقط ناجحة
  تقنيًا: هل الخيار الأقل Exposure يستحق زيادة الوقت/المسافة؟
- [ ] راجع `data/mvp_policy_config.json:1-50` وتأكد أن قيم Risk Thresholds وWeights
  وDetour/Delay Limits معتمدة من Business Owner.
- [ ] راجع أن **Policy Configuration v1.1.0** وقيم matching (`2.0 km`, `30 minutes`)
  لها موافقة واضحة من BO/TL، وأن أي تعديل لاحق سيؤدي إلى Version Bump وتحديث
  `data/scenario_manifest.json` وExpected Outcomes.
- [ ] تأكد أن المصطلحات المستخدمة أمام المستخدم هي `modeled thermal exposure` و
  `relative thermal risk` وليست Medical/Safety Claims؛ راجع `docs/approved-ui-copy.md`.

### 2. HF-02 — Runtime and Secrets Review / مراجعة التشغيل والأسرار

- [ ] شغّل `python app.py` في بيئة لا تحتوي API Keys، وتأكد أن التطبيق يبدأ في
  Demo Mode ولا يفشل عند غياب الخدمات الخارجية.
- [ ] راجع `src/config.py:115-190` وتأكد أن كل Setting جديد له validation واضح، وأن
  `configuration_version` يطابق policy version الحالي (`1.1.0`).
- [ ] اختبر `repr(Settings(...))` وLogging يدويًا وتأكد أن API keys لا تظهر في output.
- [ ] راجع `.env.example:1-22` وتأكد أنه يشرح المتغيرات الحالية بدون Secrets حقيقية.
- [ ] تأكد أن أي UI أو Service لاحق لا يقرأ Environment Variables مباشرة؛ يجب أن
  يستعمل `Settings`/dependency injection.

### 3. HF-03 — Domain Contract Review / مراجعة عقود الدومين

- [ ] نفّذ مراجعة سريعة لـ`src/domain/models.py:47-216`: Coordinates، timestamps،
  route continuity، positive duration، totals، وimmutability.
- [ ] تأكد أن كل Thermal Snapshot يستخدم `source`, `freshness`,
  `observation_time`, و`retrieved_at`، وأن Conditions تشترك في provenance الصحيح.
- [ ] شغّل `ScenarioRepository` على كل fixtures وتأكد من عدم وجود unknown IDs أو
  missing manifest references؛ راجع `src/domain/scenario_repository.py:35-175`.
- [ ] راجع هل النماذج الحالية كافية لمتطلبات HF-06/HF-07/HF-10، خصوصًا candidate IDs،
  route segments، duration، distance، وthermal snapshot linkage.
- [ ] لا تضف حقولًا mutable أو UI-specific إلى Domain Models بدون قرار معماري واضح.

### 4. HF-04 — Provider and Integration Review / مراجعة المزودين والتكامل

- [ ] قبل تفعيل Live FortyGuard، تحقق بنفسك من أن Endpoint وResponse Schema في
  `src/providers/thermal/fortyguard.py:58-214` يمثلان عقدًا (Approved Integration
  Contract) موثقًا، وليس مجرد mapping افتراضي.
- [ ] راجع `src/config.py:149-190` وتأكد أن Live Mode يتطلب API key وHTTPS Base URL
  و`FORTYGUARD_INTEGRATION_ENABLED=true`، وأن Auto Mode لا يتحول إلى Live بالخطأ.
- [ ] اختبر فشل Primary Thermal وFallback Thermal مع `TimeoutError`, connection errors,
  malformed responses، وrepository validation errors؛ يجب أن تكون النتيجة status آمنة
  وfallback reason واضحًا.
- [ ] راجع `src/providers/factory.py:147-181` وتأكد أن استبدال Thermal أو Routing
  Provider لا يحتاج تعديل Engine أو UI.
- [ ] تحقق من أن `ProviderStatus` يفرض `fallback_reason` لكل `FAILED` أو fallback
  outcome، وأن status labels لا تقول `live` عند استخدام cached/simulated data.
- [ ] راجع حدود External Routing في `src/providers/routing/external.py:18-70`، خصوصًا
  `max_alternatives` وgeometry/mode/origin/destination validation.
- [ ] سجّل قرارًا واضحًا حول Routing Vendor: هل ما زال `ExternalRoutingProvider` seam
  فقط، أم أصبح له Approved Transport Contract؟

### 5. HF-05 — Risk and Exposure Review / مراجعة الحسابات والتعرض

- [ ] راجع أن Formula في `src/engines/thermal_risk.py:19-55` لا تستخدم أي threshold
  أو weight غير موجود في `ThermalRiskSettings`.
- [ ] تأكد أن Missing Measures يتم تجاهلها ثم إعادة تطبيع Active Weights، ولا تتحول
  إلى zero risk أو default temperature.
- [ ] راجع matching policy في `src/engines/route_exposure.py:110-170`: midpoint،
  Haversine، spatial/time tolerances، deterministic ordering، وclosed `MatchReason`.
- [ ] تأكد أن route غير المكتمل يظهر `INCOMPLETE`، وأن `total_exposure_risk_minutes`
  و`high_heat_minutes` لا يتم استخدامهما كـcomplete totals عند وجود unscored segments؛
  استخدم `scored_exposure_risk_minutes` و`scored_high_heat_minutes` صراحة.
- [ ] قبل HF-06/HF-07، اتفق مع مستهلكي الـDTOs على معنى `None` في complete totals،
  وعلى أن incomplete candidate غير eligible إلا إذا عرّفت Policy لاحقة بديلًا آمنًا.
- [ ] راجع أن كل نتيجة تحتفظ بـsnapshot ID، source، freshness، observation/retrieval
  times، وconfiguration version، وأن النتيجة immutable.
- [ ] أعد تشغيل اختبارات الحدود: high-heat threshold inclusive، tolerance boundary،
  no-match، insufficient data، monotonicity، duration proportionality، وdeterminism.

### 6. Cross-cutting Go/No-Go Review / مراجعة شاملة قبل التسليم

- [ ] شغّل Quality Gate الكامل:
  `ruff check src tests/unit`، `ruff format --check src tests/unit`،
  `python -m pytest -q`، JSON validation، و`git diff --check`.
- [ ] راجع `git status --short` و`git diff --stat` للتأكد من أن التغييرات تخص HF-01
  إلى HF-05 فقط ولا توجد ملفات Secrets أو تغييرات غير مقصودة.
- [ ] نفّذ Smoke Test للـDemo مع كل providers unavailable، وتأكد من ظهور source/freshness
  وfallback labels في الـUI/service layer القادم.
- [ ] لا تبدأ HF-06/HF-07/HF-10 قبل تثبيت أسماء الحقول التالية بين الفرق:
  `RouteExposureResult`, `scored_exposure_risk_minutes`, `scored_high_heat_minutes`,
  `total_exposure_risk_minutes`, `high_heat_minutes`, `unscored_segment_ids`.
- [ ] سجّل أي قرار غير محسوم كـOpen Decision مع Owner وDue Date؛ لا تحوله إلى constant
  داخل Engine أو إلى قرار ضمني في LLM prompt.

### Go/No-Go Sign-off / قرار الانتقال

| Area / المجال | Reviewer / المراجع | Decision / القرار | Evidence / الدليل |
|---|---|---|---|
| Product contract وpolicy | BO/PM | ☐ Go / ☐ No-Go | `docs/mvp-contract.md` وapproval record |
| Runtime/secrets | TL/QA | ☐ Go / ☐ No-Go | `test_config.py` وDemo startup |
| Domain contracts | BE/TL | ☐ Go / ☐ No-Go | repository/domain tests |
| Providers/fallbacks | BE/QA | ☐ Go / ☐ No-Go | thermal/routing provider tests |
| Risk/exposure DTOs | BE/BO | ☐ Go / ☐ No-Go | engine tests وDTO consumer agreement |

**Recommended next step / الخطوة التالية المقترحة:** بعد توقيع الـGo لكل صف، ابدأ
HF-06 مع تثبيت `RouteExposureResult` كـinput contract، ثم شغّل regression suite بعد
أي تعديل على policy أو scenario fixture.
