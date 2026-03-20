#!/usr/bin/env python3
"""
混合PDF分离处理脚本（轻量版）
功能：识别混合PDF中的文字页和扫描页，返回处理结果供后续分析使用
说明：作为中间处理步骤，不单独保存文件，直接返回结果给调用者
"""

import os
import sys
import json
import hashlib
import tempfile
from pathlib import Path

def analyze_pdf_pages(pdf_path):
    """
    分析PDF每页的类型
    返回：{page_num: type}，type为'text'或'image'
    """
    try:
        import pdfplumber
    except ImportError:
        print("请安装pdfplumber: pip install pdfplumber")
        return None, None, None
    
    page_types = {}
    text_pages_content = {}
    
    with pdfplumber.open(pdf_path) as pdf:
        total_pages = len(pdf.pages)
        
        for i, page in enumerate(pdf.pages):
            page_num = i + 1
            
            # 尝试提取文本
            text = page.extract_text()
            if text and len(text.strip()) > 50:  # 超过50字符认为是文字页
                page_types[page_num] = 'text'
                text_pages_content[page_num] = text
            else:
                page_types[page_num] = 'image'
    
    return page_types, text_pages_content, total_pages

def get_pdf_info(pdf_path):
    """获取PDF基本信息"""
    file_stat = os.stat(pdf_path)
    
    # 计算MD5
    md5_hash = hashlib.md5()
    with open(pdf_path, "rb") as f:
        for chunk in iter(lambda: f.read(4096), b""):
            md5_hash.update(chunk)
    pdf_md5 = md5_hash.hexdigest()
    
    # 文件名
    filename = os.path.basename(pdf_path)
    
    return {
        "filename": filename,
        "file_path": pdf_path,
        "file_md5": pdf_md5,
        "file_size": file_stat.st_size
    }

def process_mixed_pdf(pdf_path):
    """
    主处理函数（轻量版）
    直接返回结果，不保存中间文件
    
    返回：
    {
        "status": "success",
        "pdf_info": {...},
        "page_analysis": {page: type},
        "text_pages": {page: text},  # 文字页内容
        "image_pages": [page_nums],    # 扫描页页码
        "total_pages": N
    }
    """
    if not os.path.exists(pdf_path):
        return {"status": "error", "message": f"文件不存在: {pdf_path}"}
    
    print(f"[开始] 分析PDF: {pdf_path}")
    
    # 1. 获取PDF基本信息
    pdf_info = get_pdf_info(pdf_path)
    
    # 2. 分析每页类型并提取文字页内容
    page_types, text_pages_content, total_pages = analyze_pdf_pages(pdf_path)
    
    if page_types is None:
        return {"status": "error", "message": "PDF页面分析失败"}
    
    # 3. 分类统计
    text_pages = [p for p, t in page_types.items() if t == 'text']
    image_pages = [p for p, t in page_types.items() if t == 'image']
    
    print(f"[完成] 总页数: {total_pages}, 文字页: {len(text_pages)}, 扫描页: {len(image_pages)}")
    
    # 4. 构建返回结果（直接返回，不保存中间文件）
    result = {
        "status": "success",
        "pdf_info": pdf_info,
        "page_analysis": page_types,
        "text_pages": text_pages_content,  # 文字页内容
        "image_pages": image_pages,         # 扫描页页码列表
        "total_pages": total_pages,
        "text_pages_count": len(text_pages),
        "image_pages_count": len(image_pages),
        "has_ocr_required": len(image_pages) > 0
    }
    
    return result

def process_with_ocr(result):
    """
    后续处理：调用OCR处理扫描页
    返回：完整处理结果
    """
    if not result.get('has_ocr_required'):
        return result
    
    image_pages = result.get('image_pages', [])
    print(f"[OCR] 需要OCR处理的扫描页: {image_pages}")
    
    # TODO: 这里可以调用OCR skill进行处理
    # 处理完成后，将OCR结果合并到text_pages中
    
    # 标记需要OCR处理
    result['ocr_required'] = True
    result['ocr_pages'] = image_pages
    
    return result

def main():
    """命令行入口"""
    if len(sys.argv) < 2:
        print("用法: python mixed_pdf_processor.py <pdf文件路径>")
        print("说明: 直接返回处理结果，不保存中间文件")
        sys.exit(1)
    
    pdf_path = sys.argv[1]
    
    if not os.path.exists(pdf_path):
        print(f"[错误] 文件不存在: {pdf_path}")
        sys.exit(1)
    
    result = process_mixed_pdf(pdf_path)
    
    if result["status"] == "success":
        print(f"\n[处理结果]")
        print(f"  总页数: {result['total_pages']}")
        print(f"  文字页: {result['text_pages_count']} (已提取文本)")
        print(f"  扫描页: {result['text_pages_count']} (需要OCR)")
        
        # 如果需要OCR，给出提示
        if result.get('has_ocr_required'):
            print(f"\n[提示] 扫描页需要OCR处理，请调用ocr skill")
    else:
        print(f"[失败] {result.get('message', '未知错误')}")
        sys.exit(1)

if __name__ == "__main__":
    main()
