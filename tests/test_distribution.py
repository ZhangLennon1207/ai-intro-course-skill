"""Exercise the real delivered setup ZIP in an isolated local project."""
from __future__ import annotations

import hashlib
import ast
import csv
import importlib.util
import io
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
import zipfile
import yaml

ROOT = Path(__file__).resolve().parents[1]
SEMINAR_ID = 'seminar-facilitation'
SEMINAR_AGENT = 'project-seminar-facilitator'
PRODUCTION_IDS = ('ai-course-slides', 'ai-course-handout', 'ai-course-assessment',
                  'ai-course-analytics', 'ai-course-visual')
PRODUCTION_SCRIPTS = {
    'ai-course-slides': {'build_deck.py', 'coverage_check.py', 'envcheck.py'},
    'ai-course-handout': {'build_handout.py', 'from_slides.py'},
    'ai-course-assessment': {'build_paper.py', 'make_blueprint.py', 'build_rubric.py'},
    'ai-course-analytics': {'grade.py', 'charts.py', 'merge_scores.py'},
    'ai-course-visual': {'build_figures.py'},
}
LOCAL_HELPERS = {'deid', 'kp', 'envcheck', 'coverage_check', 'font_check', 'deck_editions',
                 'voice_check', 'inspect_template', 'fetch_textbook', 'build_figures'}

# A delivered file installer may read companion sources, but must not execute
# them, create a subprocess, or connect to an account/scheduler/publisher.
GUARDED_INSTALLER = '''
import pathlib, runpy, sys
installer = pathlib.Path(sys.argv[1]).resolve()
payload = pathlib.Path(sys.argv[3]).resolve()
def guard(event, args):
    if event in {'subprocess.Popen', 'socket.connect', 'socket.getaddrinfo', 'os.system',
                 'os.exec', 'os.posix_spawn'}:
        raise AssertionError('File installation attempted external execution: ' + event)
    if event == 'exec':
        filename = pathlib.Path(args[0].co_filename)
        if filename.is_absolute() and filename.resolve().is_relative_to(payload):
            raise AssertionError('File installation executed a companion program')
sys.addaudithook(guard)
sys.argv = [str(installer), *sys.argv[2:]]
runpy.run_path(str(installer), run_name='__main__')
'''


def guarded_command(installer: Path, payload: Path, target: Path) -> list[str]:
    return [sys.executable, '-X', 'utf8', '-c', GUARDED_INSTALLER, str(installer),
            '--source-root', str(payload), '--target', str(target)]


class DistributionTests(unittest.TestCase):
    @unittest.skipUnless(all(importlib.util.find_spec(name) for name in ("pptx", "docx", "lxml")),
                         "Requires the course file generator dependencies")
    def test_installed_worksheet_and_projection_keep_questions_and_separate_answers(self):
        """Exercise the shipped programs in a project with no access to source-tree helpers."""
        version = json.loads((ROOT / "packaging/plugin.json").read_bytes())["version"]
        with tempfile.TemporaryDirectory(prefix="course-classroom-") as tmp:
            stage = Path(tmp)
            project = stage / "课堂试用"
            project.mkdir()
            with zipfile.ZipFile(ROOT / "dist" / f"ai-intro-course-setup-{version}.zip") as package:
                package.extractall(stage)
            setup = stage / "ai-intro-course-setup"
            proc = subprocess.run(guarded_command(setup / "scripts/install_project.py",
                                  setup / "assets/course-suite", project),
                                  cwd=project, text=True, capture_output=True, encoding="utf-8", timeout=60)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertEqual(json.loads(proc.stdout)["integrity"], "package_hashes_verified")
            skills = project / ".codebuddy/skills"
            handout = skills / "ai-course-handout"
            deck = skills / "ai-course-slides/scripts/build_deck.py"
            source = handout / "assets/sample-worksheet.json"
            original = source.read_bytes()
            worksheet = json.loads(original)
            section = worksheet["sections"][0]
            questions = section["exercises"]
            section["exercises"][0]["q"] = "只订阅人工智能主题，为什么会收到园艺书的提醒？"
            section["exercises"][1]["q"] = "相关的新书没有发出提醒，工具错在哪里？"
            worksheet_path = project / "本次练习.json"
            worksheet_path.write_text(json.dumps(worksheet, ensure_ascii=False), encoding="utf-8")
            story = project / "本次活动.json"
            story.write_text(json.dumps({
                "meta": {"course": worksheet["meta"]["course"], "mode": "D"},
                "slides": [{"type": "cover", "title": section["title"]},
                           *[{"type": "recall", "title": q["q"], "id": q["id"],
                              "answer": q["answer"], "note": "PRIVATE-ARCHIVE",
                              "hint": "PRIVATE-HINT"} for q in questions],
                           {"type": "end", "title": "写下判断依据"}]
            }, ensure_ascii=False), encoding="utf-8")

            def run(script, *args):
                result = subprocess.run([sys.executable, "-B", "-X", "utf8", str(script), *map(str, args)],
                                        cwd=project, capture_output=True, text=True, encoding="utf-8", timeout=60)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

            for filename, flag in (("课堂.pptx", "--classroom"), ("学生.pptx", "--student")):
                run(deck, story, filename, flag, "--strict")
            for filename, flags in (("答案.docx", []), ("练习.docx", ["--student"])):
                run(handout / "scripts/build_handout.py", worksheet_path, "-o", filename, "--strict", *flags)
            draft = project / "讲义骨架.json"
            run(handout / "scripts/from_slides.py", story, "-o", draft)
            extracted = [q for sec in json.loads(draft.read_bytes())["sections"] for q in sec["exercises"]]
            self.assertEqual([(q["id"], q["q"], q["answer"]) for q in extracted],
                             [(q["id"], q["q"], q["answer"]) for q in questions])

            def contents(name):
                with zipfile.ZipFile(project / name) as package:
                    self.assertIsNone(package.testzip())
                    return b"\n".join(package.read(n) for n in package.namelist() if n.endswith(".xml"))

            self.assertEqual(source.read_bytes(), original)
            teacher = contents("答案.docx")
            student = contents("练习.docx")
            student_ppt = contents("学生.pptx")
            self.assertIn(section["materials"][0].encode(), student)
            self.assertNotIn(b"PRIVATE-", student_ppt)
            with zipfile.ZipFile(project / "课堂.pptx") as projection:
                for i, q in enumerate(questions):
                    question_page = projection.read(f"ppt/slides/slide{2 + i * 2}.xml")
                    solution_page = projection.read(f"ppt/slides/slide{3 + i * 2}.xml")
                    answer = q["answer"].encode()
                    self.assertIn(q["q"].encode(), question_page)
                    self.assertIn(q["q"].encode(), student_ppt)
                    self.assertIn(q["q"].encode(), student)
                    self.assertNotIn(b"PRIVATE-HINT", question_page)
                    self.assertIn(answer, teacher)
                    self.assertNotIn(answer, student)
                    self.assertNotIn(answer, student_ppt)
                    self.assertNotIn(answer, question_page)
                    self.assertIn(answer, solution_page)

    def test_setup_rejects_incomplete_or_modified_payload_without_writing_project(self):
        version = json.loads((ROOT / "packaging/plugin.json").read_bytes())["version"]
        path = ROOT / "dist" / f"ai-intro-course-setup-{version}.zip"
        with tempfile.TemporaryDirectory(prefix="incomplete-setup-") as tmp:
            stage = Path(tmp)
            project = stage / "project"
            project.mkdir()
            with zipfile.ZipFile(path) as package:
                package.extractall(stage)
            setup = stage / "ai-intro-course-setup"
            manifest = setup / "assets/install-plan.json"
            plan = json.loads(manifest.read_bytes())
            payload = setup / plan["payload_root"]
            command = guarded_command(setup / plan["local_installer"], payload, project)
            seminar = payload / ".codebuddy/skills/seminar-facilitation"
            def altered(group, **changes):
                current = json.loads(manifest.read_bytes())
                current[group][0].update(changes)
                return json.dumps(current).encode()
            invalid = [
                (seminar, None),
                (seminar / "references/控场话术.md", b"altered test reference"),
                (setup / plan["artifacts"]["native_team_archive"], b"partial ZIP"),
                (manifest, altered("experts", role="member")),
                (manifest, altered("experts", sha256="0" * 64)),
                (manifest, altered("companion_skills", enable_background_by_default=True)),
                (manifest, altered("companion_skills", archive=plan["companion_skills"][1]["archive"],
                                   sha256=plan["companion_skills"][1]["sha256"])),
                (manifest, b"{}"), (manifest, None),
            ]
            for item, changed in invalid:
                with self.subTest(item=item, change=hashlib.sha256(changed or b"").hexdigest()[:8]):
                    held = stage / "held"
                    prior = item.read_bytes() if changed is not None else None
                    if changed is None:
                        item.rename(held)
                    else:
                        item.write_bytes(changed)
                    try:
                        proc = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
                        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
                        self.assertEqual(json.loads(proc.stdout)["status"], "blocked")
                        self.assertEqual(list(project.iterdir()), [])
                    finally:
                        if changed is None:
                            held.rename(item)
                        else:
                            item.write_bytes(prior)

    def test_delivered_payload_installs_and_repeats_without_registration_claims(self):
        skill = (ROOT / '.codebuddy/skills/ai-intro-course/SKILL.md').read_text(encoding='utf-8')
        version = re.search(r'^version:\s*(\d+\.\d+\.\d+)\s*$', skill, re.M)[1]
        archive_path = ROOT / 'dist' / f'ai-intro-course-setup-{version}.zip'
        self.assertTrue(archive_path.is_file(), 'Build the current distribution before running this test')
        with tempfile.TemporaryDirectory(prefix='course-distribution-') as tmp:
            stage = Path(tmp)
            with zipfile.ZipFile(archive_path) as bundle:
                for name in bundle.namelist():
                    self.assertTrue((stage / name).resolve().is_relative_to(stage.resolve()))
                bundle.extractall(stage)
            setup = stage / 'ai-intro-course-setup'
            plan = json.loads((setup / 'assets/install-plan.json').read_text(encoding='utf-8'))
            self.assertEqual(plan['project_type'], 'teacher')
            self.assertEqual(plan['project_config'], 'configs/teacher-project.md')
            self.assertEqual(plan['recommended_selection']['expert_ids'], ['ai-intro-course-team-lead'])
            self.assertEqual(plan['recommended_selection']['skill_ids'],
                             ['ai-intro-course', 'ai-frontier-weekly', *PRODUCTION_IDS, SEMINAR_ID])
            companions = {item['id']: item for item in plan['companion_skills']}
            self.assertEqual(set(companions), {'workbuddy-auto-signin', 'ai-frontier-weekly', *PRODUCTION_IDS, SEMINAR_ID})
            payload = setup / plan['payload_root']
            for companion in companions.values():
                self.assertIs(companion['install_skill_with_suite'], True)
                self.assertIs(companion['bind_to_course_experts'], companion['id'] == SEMINAR_ID)
                self.assertIs(companion['enable_background_by_default'], False)
                self.assertEqual(hashlib.sha256((setup / companion['archive']).read_bytes()).hexdigest(),
                                 companion['sha256'])
                # The uploadable ZIP and unpacked installation payload must
                # contain the same complete Skill, not just the entry prompt.
                skill_id = companion['id']
                prefix = companion['source'] + '/'
                expected = {name[len(prefix):]: value for name, value in plan['file_hashes'].items()
                            if name.startswith(prefix)}
                package = setup / companion['archive']
                self.assertEqual(package.read_bytes(), (ROOT / 'dist' / package.name).read_bytes())
                with zipfile.ZipFile(package) as skill_bundle:
                    self.assertIsNone(skill_bundle.testzip())
                    contents = {name.removeprefix(skill_id + '/'): skill_bundle.read(name)
                                for name in skill_bundle.namelist()}
                    self.assertEqual(set(contents), set(expected), skill_id)
                    self.assertIn('SKILL.md', contents)
                    for name, data in contents.items():
                        self.assertEqual(hashlib.sha256(data).hexdigest(), expected[name], skill_id + '/' + name)
                    if skill_id in PRODUCTION_IDS:
                        self.assertIn('requirements.txt', contents, skill_id)
                        self.assertIs(companion['associate_with_teacher_project'], True)
                        self.assertIs(companion['enable_publication_by_default'], False)
                        self.assertTrue((payload / companion['requirements']).is_file())
                        scripts = {Path(name).stem for name in contents
                                   if name.startswith('scripts/') and name.endswith('.py')}
                        self.assertTrue({Path(name).stem for name in PRODUCTION_SCRIPTS[skill_id]} <= scripts,
                                        'Missing generator or checker in ' + skill_id)
                        for name, data in contents.items():
                            if not name.startswith('scripts/') or not name.endswith('.py'):
                                continue
                            tree = ast.parse(data.decode('utf-8-sig'), filename=name)
                            for node in ast.walk(tree):
                                imports = ([alias.name.split('.')[0] for alias in node.names]
                                           if isinstance(node, ast.Import) else
                                           [(node.module or '').split('.')[0]]
                                           if isinstance(node, ast.ImportFrom) else [])
                                for imported in set(imports) & LOCAL_HELPERS:
                                    self.assertIn(imported, scripts,
                                                  f'{skill_id}/{name} requires missing sibling {imported}')
            weekly = companions['ai-frontier-weekly']
            self.assertIs(weekly['enable_publication_by_default'], False)
            self.assertEqual(weekly['scheduler'], 'workbuddy_native')
            for key in ('schedule_template', 'task_prompt'):
                self.assertTrue((payload / weekly[key]).is_file())
            seminar = companions[SEMINAR_ID]
            self.assertEqual(seminar['expert_ids'], [SEMINAR_AGENT])
            self.assertIs(seminar['included_in_native_team'], True)
            self.assertIs(seminar['enable_publication_by_default'], False)
            self.assertFalse((payload / 'configs/student-project.md').exists())
            for name, expected in plan['file_hashes'].items():
                self.assertEqual(hashlib.sha256((payload / name).read_bytes()).hexdigest(), expected)
            for key in ('runtime_skill', 'native_team'):
                archive = setup / plan['artifacts'][key + '_archive']
                self.assertEqual(hashlib.sha256(archive.read_bytes()).hexdigest(),
                                 plan['artifacts'][key + '_sha256'])
            target = stage / 'project'
            target.mkdir()
            unrelated = target / 'teacher-notes.md'
            unrelated.write_text('Existing teacher notes, preserved.\n', encoding='utf-8')
            command = guarded_command(setup / plan['local_installer'], payload, target)
            first = subprocess.run(command, text=True, capture_output=True, encoding='utf-8')
            self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
            receipt = target / '.codebuddy/ai-intro-course-installation.json'
            before_receipt = receipt.read_bytes()
            for name in plan['file_hashes']:
                if name.startswith('.codebuddy/'):
                    self.assertEqual((target / name).read_bytes(), (payload / name).read_bytes())
            second = subprocess.run(command, text=True, capture_output=True, encoding='utf-8')
            self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
            result = json.loads(second.stdout)
            self.assertEqual(result['status'], 'filesystem_installed')
            self.assertEqual(result["integrity"], "package_hashes_verified")
            self.assertEqual((result["expert_count"], result["skill_count"]), (6, 9))
            self.assertFalse(result["materials_retrieval_verified"])
            self.assertIs(result['account_automation_modified'], False)
            self.assertIs(result['weekly_schedule_modified'], False)
            self.assertIs(result['publication_modified'], False)
            self.assertTrue((target / '.codebuddy/skills/workbuddy-auto-signin/scripts/manage_signin.py').is_file())
            self.assertTrue((target / '.codebuddy/skills/ai-frontier-weekly/assets/weekly-report-template.html').is_file())
            self.assertTrue((target / '.codebuddy/skills/ai-frontier-weekly/requirements.txt').is_file())
            self.assertTrue((target / f'.codebuddy/agents/{SEMINAR_AGENT}.md').is_file())
            self.assertTrue((target / f'.codebuddy/skills/{SEMINAR_ID}/templates/研讨议程单.md').is_file())
            self.assertEqual(unrelated.read_text(encoding='utf-8'), 'Existing teacher notes, preserved.\n')
            self.assertEqual({path.name for path in target.iterdir()}, {'.codebuddy', 'teacher-notes.md'})
            self.assertEqual(result['changed_files'], [])
            self.assertEqual(receipt.read_bytes(), before_receipt)
            for field in ('registry_verified', 'project_binding_verified', 'runtime_verified'):
                self.assertIs(result[field], False)
            # Protect actual delivered text, CSV, and Office assets using the
            # same ownership check; a conflict must happen before any writes.
            edits = {
                '.codebuddy/skills/ai-frontier-weekly/assets/weekly-report-template.html':
                    b'<!doctype html><title>Teacher custom layout</title>',
                '.codebuddy/skills/ai-course-slides/assets/default-template.pptx': b'teacher custom Office template',
                '.codebuddy/skills/ai-course-handout/assets/knowledge-points-example.csv': b'kp_id,name\nCUSTOM,teacher mapping\n',
                '.codebuddy/skills/ai-course-assessment/scripts/build_paper.py': b'# teacher custom exporter\n',
                '.codebuddy/skills/ai-course-analytics/SKILL.md': b'# teacher analytics instructions\n',
                '.codebuddy/skills/ai-course-visual/scripts/build_figures.py': b'# teacher diagram changes\n',
                f'.codebuddy/agents/{SEMINAR_AGENT}.md': b'# teacher seminar expert changes\n',
                f'.codebuddy/skills/{SEMINAR_ID}/templates/研讨议程单.md': b'# teacher seminar agenda\n',
            }
            for name, data in edits.items():
                self.assertTrue((target / name).is_file(), name)
                (target / name).write_bytes(data)
            before_files = {path.relative_to(target).as_posix(): path.read_bytes()
                            for path in target.rglob('*') if path.is_file()}
            rejected = subprocess.run(command, text=True, capture_output=True, encoding='utf-8')
            self.assertNotEqual(rejected.returncode, 0)
            response = json.loads(rejected.stdout)
            self.assertTrue(set(edits) <= set(response['conflicts']))
            self.assertEqual({path.relative_to(target).as_posix(): path.read_bytes()
                              for path in target.rglob('*') if path.is_file()}, before_files)
            self.assertEqual(receipt.read_bytes(), before_receipt)

    def test_production_example_assets_are_usable_and_consistent_in_independent_packages(self):
        skill = (ROOT / '.codebuddy/skills/ai-intro-course/SKILL.md').read_text(encoding='utf-8')
        version = re.search(r'^version:\s*(\d+\.\d+\.\d+)\s*$', skill, re.M)[1]
        tables = []
        for skill_id in PRODUCTION_IDS:
            package = ROOT / 'dist' / f'{skill_id}-{version}-workbuddy.zip'
            self.assertTrue(package.is_file(), 'Build the current distribution before running this test')
            with zipfile.ZipFile(package) as bundle:
                if skill_id == 'ai-course-slides':
                    blob = bundle.read(skill_id + '/assets/default-template.pptx')
                    self.assertEqual(blob, (ROOT / 'addons' / skill_id / 'assets/default-template.pptx').read_bytes())
                    with zipfile.ZipFile(io.BytesIO(blob)) as presentation:
                        self.assertIsNone(presentation.testzip())
                        self.assertIn('[Content_Types].xml', presentation.namelist())
                        self.assertIn('ppt/presentation.xml', presentation.namelist())
                if skill_id in {'ai-course-handout', 'ai-course-assessment', 'ai-course-analytics'}:
                    blob = bundle.read(skill_id + '/assets/knowledge-points-example.csv')
                    self.assertEqual(blob, (ROOT / 'addons' / skill_id / 'assets/knowledge-points-example.csv').read_bytes())
                    rows = list(csv.DictReader(io.StringIO(blob.decode('utf-8-sig'))))
                    self.assertTrue(rows, 'Knowledge point example must not be empty')
                    self.assertTrue({'kp_id', 'name', 'section', 'order'} <= rows[0].keys())
                    self.assertEqual(len({row['kp_id'] for row in rows}), len(rows))
                    tables.append(rows)
                if skill_id == 'ai-course-analytics':
                    demo = bundle.read(skill_id + '/assets/demo_answers.csv')
                    self.assertEqual(demo, (ROOT / 'addons' / skill_id / 'assets/demo_answers.csv').read_bytes())
                    self.assertTrue(list(csv.DictReader(io.StringIO(demo.decode('utf-8-sig')))))
        self.assertEqual(len(tables), 3)
        self.assertEqual(tables[0], tables[1])
        self.assertEqual(tables[1], tables[2])

    def test_team_contains_six_actual_experts_and_complete_specialist_skill(self):
        manifest = json.loads((ROOT / 'packaging/plugin.json').read_text(encoding='utf-8'))
        version = manifest['version']
        lead = 'ai-intro-course-team-lead'
        expected = {lead, 'ai-intro-course-design', 'ai-intro-course-domain',
                    'ai-intro-course-assessment', 'ai-intro-course-tutor', SEMINAR_AGENT}
        team_path = ROOT / 'dist' / f'ai-intro-course-team-{version}.zip'
        setup_path = ROOT / 'dist' / f'ai-intro-course-setup-{version}.zip'
        with zipfile.ZipFile(team_path) as team_zip, zipfile.ZipFile(setup_path) as setup_zip:
            team = {name.removeprefix('ai-intro-course-team/'): team_zip.read(name)
                    for name in team_zip.namelist()}
            packaged = json.loads(team['.codebuddy-plugin/plugin.json'])
            self.assertEqual(packaged, manifest)
            self.assertEqual({Path(name).stem for name in packaged['agents']}, expected)
            self.assertEqual(packaged['agentName'], lead)
            self.assertEqual(packaged['teamInfo']['leadAgent'], lead)
            self.assertEqual(set(packaged['teamInfo']['memberAgents']), expected - {lead})
            self.assertEqual({member['id'] for member in packaged['members']}, expected)
            self.assertEqual([member['id'] for member in packaged['members'] if member['role'] == 'lead'], [lead])
            self.assertEqual(packaged['skills'], ['./skills/ai-intro-course', './skills/' + SEMINAR_ID])
            for name in ('settings.json', 'setting.json'):
                self.assertEqual(json.loads(team[name]), {'agent': lead})
            plan = json.loads(setup_zip.read('ai-intro-course-setup/assets/install-plan.json'))
            experts = {expert['id']: expert for expert in plan['experts']}
            self.assertEqual(set(experts), expected)
            self.assertEqual({item['id'] for item in plan['team_skills']}, {'ai-intro-course', SEMINAR_ID})
            for expert_id, expert in experts.items():
                front = yaml.safe_load(team['agents/' + expert_id + '.md'].decode('utf-8').split('---', 2)[1])
                actual_skills = [SEMINAR_ID] if expert_id == SEMINAR_AGENT else ['ai-intro-course']
                self.assertEqual(front['name'], expert_id)
                self.assertEqual(front['skills'], actual_skills)
                self.assertEqual(expert['skill_ids'], actual_skills)
                self.assertEqual(team['agents/' + expert_id + '.md'],
                                 setup_zip.read('ai-intro-course-setup/assets/course-suite/' + expert['source']))
            for member in packaged['members']:
                self.assertEqual(team[member['avatar']], (ROOT / 'packaging' / member['avatar']).read_bytes())
            for item in plan['team_skills']:
                prefix = item['source'] + '/'
                expected_files = {name[len(prefix):]: digest for name, digest in plan['file_hashes'].items()
                                  if name.startswith(prefix)}
                team_files = {name[len('skills/' + item['id'] + '/'):]: blob for name, blob in team.items()
                              if name.startswith('skills/' + item['id'] + '/')}
                self.assertEqual(set(team_files), set(expected_files))
                for name, blob in team_files.items():
                    self.assertEqual(hashlib.sha256(blob).hexdigest(), expected_files[name])
            # Only the supplied facilitation method ships; no unavailable live
            # room, model credentials, or classroom contribution database.
            self.assertFalse(any('scripts/seminar-room/' in name or Path(name).name.casefold() in {'llm.json', 'rooms.json'}
                                 for name in team))
        report = json.loads((ROOT / 'dist/build-report.json').read_text(encoding='utf-8'))
        self.assertEqual(report['native_experts'], 6)
        self.assertEqual(report['runtime_skills'], 2)
        self.assertEqual(report['business_skills_total'], 9)
        self.assertEqual(set(report['team_skill_ids']), {'ai-intro-course', SEMINAR_ID})


if __name__ == '__main__':
    unittest.main()
