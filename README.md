# MMADS 胸片辅助筛查演示

Vue 3 + FastAPI + SQLite。ResNet18 提供整图分类分数，YOLO 标出待复核区域，文本规则提供可追溯的关键词线索。课设演示使用公开或合成样例。系统无法自动确认影像模态，也不提供确诊、临床风险评级或用药决定。

## 在本机启动

推荐使用已验证的 Python 3.13。Node.js 和前端依赖应在 `frontend` 目录运行。

```powershell
python -m pip install -r requirements.txt
python -m uvicorn main:app --app-dir backend --host 127.0.0.1 --port 8000
```

另开一个终端，由项目根目录运行：

```powershell
cd frontend
npm ci
npm run dev
```

访问 `http://localhost:8092`。正式演示可以改用 `npm run build` 后执行 `npm run preview -- --port 8092`。Vite 会将 `/api` 转发到本机 8000 端口。其他部署方式应提供同源 `/api` 代理，或在构建时设置 `VITE_API_BASE_URL`。

## 账号和演示数据

云端模型可在项目根目录 `.env` 中配置（参考 `.env.example`）；后端会自动加载，修改后需重启。已有进程环境变量优先。`.env` 已被 Git 忽略，请勿提交密钥。

- 注册页可选择患者或申请医师账号。首次登录自动进入资料完善页面，患者填写姓名、性别、年龄及选填健康史后进入检查工作台；医师填写姓名、医疗机构、科室、职称和执业证书编号，管理员在管理面板核实资质后开通权限。仅管理员才能执行审核。登录页面使用用户名或账号编号，联系方式用于联系。
- 个人主页的「编辑完整资料」与首次完善资料使用同一个表单；账号名和联系方式等来自注册账号，姓名、健康史或医师执业信息来自相应的角色档案。医师在机器辅诊的患者选择框中点击已有诊疗关系的患者，即可填入姓名、性别、年龄及健康史；从检查工作台打开患者申请时会同时载入该次主诉和上传的胸片。
- 后端默认使用 `backend/medical_system.db`。若不想改动已有库，启动前在后端终端设置 `MMADS_DB_PATH` 为另一个绝对路径。
- 如需演示管理员，在后端启动之前设置 `MMADS_ADMIN_USERNAME` 与 `MMADS_ADMIN_PASSWORD`（至少 10 个字符），启动时按需创建。旧库启用过内置管理员的，设置后可更新仍使用旧默认密码的账号，原用户名保留。
- 如需演示关联病历，可设置 `MMADS_DEMO_PATIENT_USERNAME` 和 `MMADS_DEMO_PATIENT_PASSWORD`（至少 8 个字符）。启动时创建编号为 `demo-patient` 的示例患者，患者登录后向指定医师提交检查请求即可建立检查关系。
- 旧会话在升级后需要重新登录。已有账号使用原密码正常登录后会升级密码哈希。

## 演示流程

1. 患者进入「我的检查」，保存个人档案，选择医师，提交主诉及可选胸片，确认资料共享。云端处理授权可独立选择并撤回。
2. 医师从「检查工作台」打开请求，或选择已有授权的患者创建草稿。上传普通图片或未压缩单帧 CR/DX 胸部 DICOM（上限 12 MiB），也可用摄像头拍摄已有胸片。系统提供尺寸、对比度、模糊和曝光技术提示，医师核对影像类型及患者归属后才可启动影像分析。主诉支持中英文常见症状规则。
3. 若需要云端复核，在后端进程设置 `SILICONFLOW_API_KEY` 并重启。取得本次授权后，医师可选择快速摘要（一次请求）或三角色会诊（两个角色并行，最后汇总）。发送结构化分数、状态及匹配词。云端任务使用数据库、有限并发和 SSE 更新。重新打开历史报告可恢复进度或查看已保存结果。
4. 医师核对本地证据、可选云端复核和患者信息，填写确认结论及建议，发布报告。发布时同时形成病历；修订必须发布新版本。患者只可下载自己的正式版本，医生可查看自己负责的报告及历史影像对比。未关联草稿可由医师导出作专业复核。

## 模型与商业部署准备

- `MMADS_PREPROCESS_PROFILE` 默认 `clahe_gray_v1`，可选择 `rgb_resize_v1`。训练、验证与推理共用配置；`MMADS_MODEL_PATH` 指向 ResNet18 权重，`MMADS_DATA_DIR` 指向数据集。报告记录权重 SHA-256 摘要和预处理配置。现有权重的训练来源和临床性能仍待验证。
- 数据集须按 `train/val/test` 和 `NORMAL/PNEUMONIA` 组织。运行 `train_pneumonia.py` 训练及 `test.py` 评估之前，需准备经过授权且按患者划分的数据；评估脚本输出分类指标、敏感度、特异度、ROC-AUC 和 Brier 分数。临床阈值、外部验证、图像模态自动分类、完整 DICOM 诊断级阅片及 PACS 集成仍待完成。
- 当前使用本地 SQLite。真实部署前仍需完善数据加密、备份恢复、身份资质核验、审计管理、留存策略、网络安全和临床验证。旧通用聊天、自由文本云端病历分析与自动用药推荐接口已停用，证据复核使用受控工作台。现有 API 密钥可继续配置。

## 回归测试

```powershell
# 项目根目录
python -m unittest discover -s backend -p test_diagnosis_reports.py -v

cd frontend
npm run test:unit -- --run
npm run build
```

后端测试使用隔离 SQLite、合成图像及模拟云端响应。

使用有 `test.json` 标注的 ChestX-Det10 测试集，可进一步运行真实模型和业务闭环测试（替换为实际 `test_data` 路径）：

```powershell
.\.conda\python.exe -B backend\smoke_clinical_workflow.py "D:\path\to\test_data" --limit 12 --cloud deep
```

该脚本在临时数据库中创建测试账号、填写资料、审核医师、提交胸片、发布报告并验证患者 PDF 与访问权限。指定 `--cloud` 时会使用已配置的云端 API；不指定时只验证本地流程。ChestX-Det10 的标注为胸片异常类型，无法直接计算肺炎二分类准确率。
