from sqlalchemy import create_engine, Column, Integer, String, Boolean, DateTime, Text, ForeignKey, JSON, select
from sqlalchemy.orm import relationship
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, Session, relationship
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.sql import func
from sqlalchemy.ext.mutable import MutableDict, MutableList
import os
from pathlib import Path

# Uvicorn does not load `.env` unless you pass `--env-file`; load before MYSQL_* reads.
try:
    from dotenv import load_dotenv

    _fluent_flask_root = Path(__file__).resolve().parents[2]
    load_dotenv(_fluent_flask_root / ".env")
except ImportError:
    pass

from fastapi import HTTPException
# from flask_sqlalchemy import SQLAlchemy

# db = SQLAlchemy()

# Get MySQL password from Docker secrets
mysql_password_secret_path = '/run/secrets/fluent_db_password'
if os.path.exists(mysql_password_secret_path):
    with open(mysql_password_secret_path, 'r') as secret_file:
        mysql_password = secret_file.read().strip()
else:
    mysql_password = os.getenv('MYSQL_PASSWORD')

mysql_password_act_secret_path = '/run/secrets/fluent_db_password_act'
if os.path.exists(mysql_password_act_secret_path):
    with open(mysql_password_act_secret_path, 'r') as secret_file:
        mysql_password_act = secret_file.read().strip()
else:
    mysql_password_act = os.getenv('MYSQL_PASSWORD_ACT')

# Main database connection
_mysql_port = os.getenv("MYSQL_PORT") or "3306"
DATABASE_URL = f"mysql+pymysql://{os.getenv('MYSQL_USER')}:{mysql_password}@{os.getenv('MYSQL_HOST')}:{_mysql_port}/{os.getenv('MYSQL_DATABASE')}"
engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# ACT database connection
# Get ACT database environment variables with fallbacks
mysql_user_act = os.getenv('MYSQL_USER_ACT')
mysql_host_act = os.getenv('MYSQL_HOST_ACT')
mysql_port_act = os.getenv('MYSQL_PORT_ACT', '3306')  # Default MySQL port
mysql_database_act = os.getenv('MYSQL_DATABASE_ACT')

# Check if required ACT database variables are set
if not all([mysql_user_act, mysql_host_act, mysql_database_act]):
    # print("Warning: ACT database environment variables not fully configured. ACT database features will be disabled.")
    # print(f"MYSQL_USER_ACT: {mysql_user_act}")
    # print(f"MYSQL_HOST_ACT: {mysql_host_act}")
    # print(f"MYSQL_PORT_ACT: {mysql_port_act}")
    # print(f"MYSQL_DATABASE_ACT: {mysql_database_act}")
    # Set a dummy connection string to prevent errors
    ACT_DATABASE_URL = "mysql+pymysql://dummy:dummy@localhost:3306/dummy"
    act_engine = None
else:
    ACT_DATABASE_URL = f"mysql+pymysql://{mysql_user_act}:{mysql_password_act}@{mysql_host_act}:{mysql_port_act}/{mysql_database_act}"
    act_engine = create_engine(ACT_DATABASE_URL)
# Create SessionLocalAct only if act_engine is available
if act_engine is not None:
    SessionLocalAct = sessionmaker(autocommit=False, autoflush=False, bind=act_engine)
else:
    # Create a dummy sessionmaker to prevent import errors
    SessionLocalAct = None

Base = declarative_base()
ActBase = declarative_base()

# Dependency to get DB session
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# Dependency to get ACT DB session
def get_act_db():
    if SessionLocalAct is None:
        raise HTTPException(status_code=503, detail="ACT database not configured")
    db_act = SessionLocalAct()
    try:
        yield db_act
    finally:
        db_act.close()

class Crosstab(Base):
    __tablename__ = 'cross-tabs'
    id = Column(Integer, primary_key=True)
    survey_id = Column(Integer, nullable=False)
    user_id = Column(Integer, nullable=False)
    name = Column(String(100), nullable=False)
    config = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now())

    def __repr__(self):
        return f'<Crosstab {self.name}>'


class Record(Base):
    __tablename__ = 'records'
    id = Column(Integer, primary_key=True)
    survey_code = Column(String(15), nullable=False)
    participant_id = Column(String(255), nullable=False)
    test_id = Column(Boolean)
    status = Column(String(10), nullable=False)
    part = Column(JSON, nullable=True)
    url_data = Column(JSON, nullable=True)
    participant_data = Column(JSON, nullable=True)
    recruiter_data = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now())
    act_record = relationship('ActRecord', back_populates='record', uselist=False)

    @hybrid_property
    def merged_data(self):
        if self.act_record:
            return {**self.url_data, **self.act_record.data}
        else:
            return self.url_data

    @merged_data.expression
    def merged_data(cls):
        return select([func.jsonb_agg(cls.url_data, ActRecord.data)]).where(cls.id == Record.id).as_scalar()

    def __repr__(self):
        return f'<Record {self.id}>'


class ActRecord(Base):
    __tablename__ = 'act_records'
    id = Column(Integer, primary_key=True)
    record_id = Column(Integer, ForeignKey('records.id'), nullable=False)
    survey_id = Column(Integer, ForeignKey('surveys.id'), nullable=False)
    data = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), default=func.now())
    updated_at = Column(DateTime(timezone=True), default=func.now(), onupdate=func.now())
    record = relationship('Record', back_populates='act_record')

    def __repr__(self):
        return f'<ActRecord {self.id}>'


class Workspace(Base):
    __tablename__ = 'workspaces'
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, nullable=False)
    survey_id = Column(Integer, nullable=False)
    name = Column(String(100), nullable=False)
    config = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now())

    def __repr__(self):
        return f'<Workspace {self.name}>'


class Widget(Base):
    __tablename__ = 'a_widgets'
    id = Column(Integer, primary_key=True)
    workspace_id = Column(Integer, ForeignKey('workspaces.id'), nullable=False)
    config = Column(JSON, nullable=True)
    results = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now())

    def __repr__(self):
        return f'<Widget {self.id}>'


class Survey(Base):
    __tablename__ = 'surveys'
    id = Column(Integer, primary_key=True)
    name = Column(String(255), nullable=False)
    code = Column(String(255), nullable=False)
    config = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    cluster_summaries = relationship('ClusterSummary', back_populates='survey')

    def __repr__(self):
        return f'<Survey {self.name}>'


class ClusterWorkspace(Base):
    __tablename__ = 'cluster_workspaces'
    id = Column(Integer, primary_key=True)
    survey_id = Column(Integer, ForeignKey('surveys.id'), nullable=False)
    user_id = Column(Integer, ForeignKey('users.id'), nullable=False)
    name = Column(String(100), nullable=False)
    config = Column(JSON, nullable=True)
    zscore = Column(JSON, nullable=True)
    silhouette = Column(JSON, nullable=True)
    cluster = Column(JSON, nullable=True)
    plot = Column(JSON, nullable=True)
    plot_image = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    cluster_summaries = relationship('ClusterSummary', back_populates='cluster_workspace')

    def __repr__(self):
        return f'<ClusterWorkspace {self.name}>'


class User(Base):
    __tablename__ = 'users'
    id = Column(Integer, primary_key=True)
    name = Column(String(255), nullable=False)
    email = Column(String(255), nullable=False, unique=True)
    email_verified_at = Column(DateTime, nullable=True)
    password = Column(String(255), nullable=False)
    remember_token = Column(String(100), nullable=True)
    current_team_id = Column(Integer, ForeignKey('teams.id'), nullable=True)
    profile_photo_path = Column(String(2048), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    current_team = relationship('Team', back_populates='users')
    cluster_summaries = relationship('ClusterSummary', back_populates='user')
    analysis_clusters = relationship('AnalysisCluster', back_populates='user')
    analysis_path = relationship('PathAnalysis', back_populates='user')

    def __repr__(self):
        return f'<User {self.name}>'


class Team(Base):
    __tablename__ = 'teams'
    id = Column(Integer, primary_key=True)
    name = Column(String(255), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    users = relationship('User', back_populates='current_team')

    def __repr__(self):
        return f'<Team {self.name}>'


class ClusterSummary(Base):
    __tablename__ = 'cluster_summaries'
    id = Column(Integer, primary_key=True)
    survey_id = Column(Integer, ForeignKey('surveys.id'), nullable=False)
    user_id = Column(Integer, ForeignKey('users.id'), nullable=False)
    cluster_workspace_id = Column(Integer, ForeignKey('cluster_workspaces.id'), nullable=False)
    name = Column(String(100), nullable=False)
    config = Column(JSON, nullable=True)
    zscore = Column(JSON, nullable=True)
    silhouette = Column(JSON, nullable=True)
    cluster = Column(JSON, nullable=True)
    plot = Column(JSON, nullable=True)
    plot_image = Column(JSON, nullable=True)
    cases = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    survey = relationship('Survey', back_populates='cluster_summaries')
    user = relationship('User', back_populates='cluster_summaries')
    cluster_workspace = relationship('ClusterWorkspace', back_populates='cluster_summaries')

    def __repr__(self):
        return f'<ClusterSummary {self.name}>'

# AnalysisProject model
class AnalysisProject(Base):
    __tablename__ = 'analysis_projects'

    id = Column(Integer, primary_key=True)
    analysis_folders_id = Column(Integer, ForeignKey('analysis_folders.id'), nullable=False)
    name = Column(String(255), nullable=False)
    config = Column(MutableDict.as_mutable(JSON), nullable=False)
    selected_variables = Column(MutableList.as_mutable(JSON), nullable=True)
    demographic_variables = Column(JSON, nullable=True)
    filter_variables = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    deleted_at = Column(DateTime(timezone=True), nullable=True)

    folder = relationship('AnalysisFolder', back_populates='projects')
    analysis_clusters = relationship('AnalysisCluster', back_populates='analysis_project')
    analysis_path = relationship('PathAnalysis', back_populates='analysis_project')

# AnalysisFolder model
class AnalysisFolder(Base):
    __tablename__ = 'analysis_folders'

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id'), nullable=False)
    name = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    variables = Column(JSON, nullable=True)
    config = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    deleted_at = Column(DateTime(timezone=True), nullable=True)

    projects = relationship('AnalysisProject', back_populates='folder', lazy=True)

class AnalysisCluster(Base):
    __tablename__ = 'analysis_clusters'

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id'), nullable=False)
    analysis_project_id = Column(Integer, ForeignKey('analysis_projects.id'), nullable=False)
    trial_name = Column(String(255), nullable=False)
    config = Column(JSON, nullable=True)
    cluster = Column(JSON, nullable=True)
    silhouette = Column(JSON, nullable=True)
    result = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    user = relationship('User', back_populates='analysis_clusters')
    analysis_project = relationship('AnalysisProject', back_populates='analysis_clusters')

    def __repr__(self):
        return f'<AnalysisCluster {self.trial_name}>'
    
class PathAnalysis(Base):
    __tablename__ = 'analysis_path'

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id'), nullable=False)
    analysis_project_id = Column(Integer, ForeignKey('analysis_projects.id'), nullable=False)
    trial_name = Column(String(255), nullable=False)
    config = Column(JSON, nullable=True)
    path_analysis = Column(JSON, nullable=True)
    result = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    user = relationship('User', back_populates='analysis_path')
    analysis_project = relationship('AnalysisProject', back_populates='analysis_path')

    def __repr__(self):
        return f'<PathAnalysis {self.trial_name}>'

class SurveyWorkspace(Base):
    __tablename__ = 'survey_workspaces'
    id = Column(Integer, primary_key=True)
    survey_id = Column(Integer, ForeignKey('surveys.id'), nullable=False)
    user_id = Column(Integer, ForeignKey('users.id'), nullable=False)
    name = Column(String(100), nullable=False)
    config = Column(JSON, nullable=True)
    workspace_metadata = Column('metadata', JSON, nullable=True)
    result = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    deleted_at = Column(DateTime(timezone=True), nullable=True)

    # survey = relationship('Survey', back_populates='survey_workspaces')
    # user = relationship('User', back_populates='survey_workspaces')

    def __repr__(self):
        return f'<SurveyWorkspace {self.name}>'

class Filter(Base):
    __tablename__ = "filters"  
    id = Column(Integer, primary_key=True, autoincrement=True)
    survey_id = Column(Integer, ForeignKey('surveys.id'), nullable=False)
    name = Column(String(255), nullable=False)
    details = Column(JSON, nullable=True)
    user_id = Column(Integer, ForeignKey('users.id'), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    deleted_at = Column(DateTime(timezone=True), nullable=True)

    def __repr__(self):
        return f'<Filter {self.name}>'

class Group(Base):
    __tablename__ = "groups" 

    id = Column(Integer, primary_key=True, autoincrement=True)
    survey_id = Column(Integer, ForeignKey('surveys.id'), nullable=False)
    user_id = Column(Integer, ForeignKey('users.id'), nullable=False)
    name = Column(String(255), nullable=False)
    config = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    deleted_at = Column(DateTime(timezone=True), nullable=True)

    def __repr__(self):
        return f'<Group {self.name}>'

# At the bottom of db/sql.py
def get_folder_by_id(db: Session, folder_id: int) -> AnalysisFolder | None:
    return db.query(AnalysisFolder).filter(AnalysisFolder.id == folder_id).first()


class ActProject(ActBase):
    __bind_key__ = os.getenv('MYSQL_DATABASE_ACT')
    __tablename__ = 'projects'

    id = Column(Integer, primary_key=True)
    code = Column(String(255), nullable=False)

    def __repr__(self):
        return f'<ActProject {self.id}:{self.code}>'


class ActVariable(ActBase):
    __bind_key__ = os.getenv('MYSQL_DATABASE_ACT')
    __tablename__ = 'variables'

    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey('projects.id'), nullable=False)
    name = Column(String(255), nullable=False)
    config = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    project = relationship('ActProject', backref='variables', lazy=True)

    def __repr__(self):
        return f'<ActVariable {self.name} (proj {self.project_id})>'
