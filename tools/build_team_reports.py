"""Build the two plain-language Word reports using the bundled document runtime."""
import argparse
import json
from pathlib import Path
from docx import Document
from docx.shared import Inches,Pt,RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT,WD_CELL_VERTICAL_ALIGNMENT
from docx.opc.constants import RELATIONSHIP_TYPE


def font(run,size=11,bold=False):
    run.font.name='Microsoft YaHei';run.font.size=Pt(size);run.bold=bold
    run.font.color.rgb=RGBColor(0,0,0)
    run._element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),'Microsoft YaHei')


def para(doc,text,style=None,size=11):
    p=doc.add_paragraph(style=style);font(p.add_run(text),size)
    p.paragraph_format.space_after=Pt(7);p.paragraph_format.line_spacing=1.22
    return p


def table(doc,block):
    cols=block['columns'];t=doc.add_table(rows=1,cols=len(cols));t.autofit=False;t.alignment=WD_TABLE_ALIGNMENT.CENTER
    widths=block.get('widths',[1.12,2.88,2.84] if len(cols)==3 else [1.72,5.12])
    for col,width in zip(t.columns,widths):col.width=Inches(width)
    for i,v in enumerate(cols):t.rows[0].cells[i].text=v
    h=OxmlElement('w:tblHeader');t.rows[0]._tr.get_or_add_trPr().append(h)
    for row in block['rows']:
        for cell,text in zip(t.add_row().cells,row):cell.text=text
    for row_index,row in enumerate(t.rows):
        keep=OxmlElement('w:cantSplit');row._tr.get_or_add_trPr().append(keep)
        for i,cell in enumerate(row.cells):
            cell.width=Inches(widths[i]);cell.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
            pr=cell._tc.get_or_add_tcPr();borders=OxmlElement('w:tcBorders')
            for edge in ('top','left','bottom','right'):
                e=OxmlElement('w:'+edge);e.set(qn('w:val'),'single');e.set(qn('w:sz'),'4');e.set(qn('w:color'),'D9D9D9');borders.append(e)
            pr.append(borders);m=OxmlElement('w:tcMar')
            for edge in ('top','left','bottom','right'):
                e=OxmlElement('w:'+edge);e.set(qn('w:w'),'90');e.set(qn('w:type'),'dxa');m.append(e)
            pr.append(m)
            if row_index==0:
                shade=OxmlElement('w:shd');shade.set(qn('w:fill'),'E9EDF0');pr.append(shade)
            for p in cell.paragraphs:
                p.paragraph_format.space_after=Pt(2);p.paragraph_format.space_before=Pt(2);p.paragraph_format.line_spacing=1.12
                if row_index==0:p.paragraph_format.keep_with_next=True
                for run in p.runs:font(run,10.5,row_index==0)
    space=doc.add_paragraph();space.paragraph_format.space_after=Pt(0);space.paragraph_format.line_spacing=Pt(3);font(space.add_run(''),3)


def hyperlink(p,text,url):
    rel=p.part.relate_to(url,RELATIONSHIP_TYPE.HYPERLINK,is_external=True)
    link=OxmlElement('w:hyperlink');link.set(qn('r:id'),rel)
    r=OxmlElement('w:r');prop=OxmlElement('w:rPr')
    for tag,value in [('color','245D76'),('sz','19')]:
        e=OxmlElement('w:'+tag);e.set(qn('w:val'),value);prop.append(e)
    r.append(prop);textnode=OxmlElement('w:t');textnode.text=text;r.append(textnode);link.append(r);p._p.append(link)


def build(report,dest):
    d=Document();s=d.sections[0]
    s.page_width=Inches(8.5);s.page_height=Inches(11)
    s.left_margin=s.right_margin=Inches(.83);s.top_margin=Inches(.72);s.bottom_margin=Inches(.7)
    s.header_distance=Inches(.25);s.footer_distance=Inches(.28)
    for name in ('Normal','Title','Subtitle','Heading 1','Heading 2'):
        st=d.styles[name];st.font.name='Microsoft YaHei';st.font.color.rgb=RGBColor(0,0,0)
        st._element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),'Microsoft YaHei')
    d.styles['Normal'].font.size=Pt(11)
    for name,size in [('Title',21),('Heading 1',16),('Heading 2',12)]:
        d.styles[name].font.size=Pt(size);d.styles[name].paragraph_format.space_before=Pt(10);d.styles[name].paragraph_format.space_after=Pt(10)
    header=s.header.paragraphs[0];font(header.add_run(report.get('running_header','产业技术需求助手    阶段交接    2026年10月25日')),8.5)
    footer=s.footer.paragraphs[0];footer.alignment=WD_ALIGN_PARAGRAPH.RIGHT;font(footer.add_run('第 '),9)
    field=OxmlElement('w:fldSimple');field.set(qn('w:instr'),'PAGE');footer._p.append(field);font(footer.add_run(' 页'),9)
    title=d.add_paragraph(style='Title');font(title.add_run(report['title']),21,True)
    para(d,report['subtitle'],size=9.5)
    for i,page in enumerate(report['pages']):
        p=d.add_paragraph(style='Heading 1');font(p.add_run(page['heading']),16,True)
        for block in page['blocks']:
            if block['type']=='table':table(d,block)
            elif block['type']=='heading':
                p=d.add_paragraph(style='Heading 2');font(p.add_run(block['text']),12,True)
            elif block['type']=='bullet':
                for text in block['items']:para(d,text,'List Bullet')
            else:para(d,block['text'])
        if i==len(report['pages'])-1:
            p=d.add_paragraph(style='Heading 2');font(p.add_run('主要来源'),12,True)
            for n,source in enumerate(report['sources'],1):
                p=d.add_paragraph();p.paragraph_format.space_after=Pt(3)
                font(p.add_run(f'{n}  '),9.5);hyperlink(p,source['title'],source['url'])
    d.core_properties.title=report['title'];d.core_properties.author='产业技术需求助手项目组';d.core_properties.subject=report.get('subject','程序事实与研究方法阶段交接')
    # The bundled base template contains a blue Title paragraph border.
    for root in (d.styles.element,d._element):
        for border in list(root.iter(qn('w:pBdr'))):border.getparent().remove(border)
    path=dest/report['filename'];d.save(path);return path


if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--content',type=Path,required=True);ap.add_argument('--output',type=Path,required=True);a=ap.parse_args()
    a.output.mkdir(parents=True,exist_ok=True)
    reports=json.loads(a.content.read_text(encoding='utf8'))
    for r in reports:print(build(r,a.output))
